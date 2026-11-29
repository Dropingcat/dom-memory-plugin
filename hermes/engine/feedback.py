"""Session feedback tracker: record injections, track skill loads, compute labels.

The router decides a queue; the agent decides what to load.  This module keeps the two
observations apart and only then compares them:

* ``InjectionRecord`` -- what the router *offered* for one step (queue + fingerprint).
* ``LoadRecord``      -- what the agent *actually loaded* (one per skill tool call).

Comparison produces ``StepLabels`` per step:

==========  ==============================================================
``hit``     queued AND loaded -- the router's offer was taken.
``miss``    loaded BUT not queued -- the router failed to offer a skill that
            was needed.
``excess``  queued BUT never loaded once the step closed (a newer step was
            injected, or ``EXCESS_TURNS`` requests passed without a load).
``silence`` nothing queued and nothing loaded -- no evidence either way.
==========  ==============================================================

Weight deltas are a fixed vocabulary too: hit ``+0.05``, miss ``-0.03``,
excess ``-0.02``, silence ``0``.  ``SessionTracker`` is a pure in-memory ledger:
same events -> same labels.  ``FeedbackStore`` adds a best-effort JSON sidecar so
two hook processes (the producer and ``execute.after``) share one session state;
the store is derived data -- a missing or corrupt file is an empty session, and a
failed write is ignored rather than breaking routing.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

SCHEMA = 1

# A queued skill that was never loaded is only an ``excess`` once the step has closed:
# either a newer injection arrived or this many requests passed.
EXCESS_TURNS = 10

HIT_DELTA = 0.05
MISS_DELTA = -0.03
EXCESS_DELTA = -0.02
FEEDBACK_DELTAS = {
    'hit': HIT_DELTA,
    'miss': MISS_DELTA,
    'excess': EXCESS_DELTA,
    'silence': 0.0,
}

STORE_ENV = 'DOM_FEEDBACK_DIR'


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _text(value) -> str:
    return str(value or '').strip()


def _skills(value) -> list[str]:
    """Normalise a skill list: strings only, stripped, first occurrence wins."""
    if value is None:
        return []
    if isinstance(value, (str, bytes)):
        value = (value,)
    seen: list[str] = []
    try:
        items = value
        for item in items:
            skill = _text(item)
            if skill and skill not in seen:
                seen.append(skill)
    except TypeError:
        skill = _text(value)
        if skill:
            seen.append(skill)
    return seen


@dataclass(frozen=True)
class InjectionRecord:
    """One router offer.  ``turn``/``seq`` are internal ordering aids, never rewritten."""

    session_id: str
    step_id: str
    fingerprint: str
    queued_skills: list[str] = field(default_factory=list)
    injected_at: str = ''
    turn: int = 0
    seq: int = 0

    def __post_init__(self):
        object.__setattr__(self, 'session_id', str(self.session_id or ''))
        object.__setattr__(self, 'step_id', _text(self.step_id))
        object.__setattr__(self, 'fingerprint', _text(self.fingerprint))
        object.__setattr__(self, 'queued_skills', _skills(self.queued_skills))
        object.__setattr__(self, 'injected_at', str(self.injected_at or ''))
        object.__setattr__(self, 'turn', max(0, int(self.turn)))
        object.__setattr__(self, 'seq', max(0, int(self.seq)))

    def to_dict(self) -> dict:
        return {
            'session_id': self.session_id,
            'step_id': self.step_id,
            'fingerprint': self.fingerprint,
            'queued_skills': list(self.queued_skills),
            'injected_at': self.injected_at,
            'turn': self.turn,
            'seq': self.seq,
        }

    @classmethod
    def from_dict(cls, row: dict) -> 'InjectionRecord':
        return cls(
            session_id=row.get('session_id', ''),
            step_id=row.get('step_id', ''),
            fingerprint=row.get('fingerprint', ''),
            queued_skills=row.get('queued_skills') or [],
            injected_at=row.get('injected_at', ''),
            turn=row.get('turn') or 0,
            seq=row.get('seq') or 0,
        )


@dataclass(frozen=True)
class LoadRecord:
    """One skill the agent actually loaded."""

    session_id: str
    skill_id: str
    loaded_at: str = ''
    via_queue: bool = False
    turn: int = 0
    seq: int = 0

    def __post_init__(self):
        object.__setattr__(self, 'session_id', str(self.session_id or ''))
        object.__setattr__(self, 'skill_id', _text(self.skill_id))
        object.__setattr__(self, 'loaded_at', str(self.loaded_at or ''))
        object.__setattr__(self, 'via_queue', bool(self.via_queue))
        object.__setattr__(self, 'turn', max(0, int(self.turn)))
        object.__setattr__(self, 'seq', max(0, int(self.seq)))

    def to_dict(self) -> dict:
        return {
            'session_id': self.session_id,
            'skill_id': self.skill_id,
            'loaded_at': self.loaded_at,
            'via_queue': self.via_queue,
            'turn': self.turn,
            'seq': self.seq,
        }

    @classmethod
    def from_dict(cls, row: dict) -> 'LoadRecord':
        return cls(
            session_id=row.get('session_id', ''),
            skill_id=row.get('skill_id', ''),
            loaded_at=row.get('loaded_at', ''),
            via_queue=bool(row.get('via_queue')),
            turn=row.get('turn') or 0,
            seq=row.get('seq') or 0,
        )


@dataclass(frozen=True)
class StepLabels:
    """The comparison for one step.  ``weight_delta`` is the net recommendation."""

    step_id: str
    hit: list[str] = field(default_factory=list)
    miss: list[str] = field(default_factory=list)
    excess: list[str] = field(default_factory=list)
    silence: bool = False
    weight_delta: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, 'step_id', _text(self.step_id))
        object.__setattr__(self, 'hit', _skills(self.hit))
        object.__setattr__(self, 'miss', _skills(self.miss))
        object.__setattr__(self, 'excess', _skills(self.excess))
        object.__setattr__(self, 'silence', bool(self.silence))
        object.__setattr__(self, 'weight_delta', round(float(self.weight_delta), 6))

    @property
    def skill_deltas(self) -> dict[str, float]:
        """Recommended per-skill delta (a skill can only carry one label per step)."""
        deltas: dict[str, float] = {}
        for skill in self.hit:
            deltas[skill] = round(deltas.get(skill, 0.0) + HIT_DELTA, 6)
        for skill in self.miss:
            deltas[skill] = round(deltas.get(skill, 0.0) + MISS_DELTA, 6)
        for skill in self.excess:
            deltas[skill] = round(deltas.get(skill, 0.0) + EXCESS_DELTA, 6)
        return deltas

    def to_dict(self) -> dict:
        return {
            'step_id': self.step_id,
            'hit': list(self.hit),
            'miss': list(self.miss),
            'excess': list(self.excess),
            'silence': self.silence,
            'weight_delta': self.weight_delta,
        }

    @classmethod
    def from_dict(cls, row: dict) -> 'StepLabels':
        return cls(
            step_id=row.get('step_id', ''),
            hit=row.get('hit') or [],
            miss=row.get('miss') or [],
            excess=row.get('excess') or [],
            silence=bool(row.get('silence')),
            weight_delta=row.get('weight_delta') or 0.0,
        )


class SessionTracker:
    """Per-session observer: injections -> loads -> labels.

    One instance may carry several sessions; every event is keyed by ``session_id``
    and ``compute_labels``/``weight_delta`` never look across sessions (the
    ``two sessions do not interfere`` invariant).  ``turn`` is a request clock: the
    producer advances it once per model request, so ``EXCESS_TURNS`` counts requests,
    not wall-clock seconds (which would make the labels unreproducible).
    """

    def __init__(self, excess_turns: int = EXCESS_TURNS):
        self._excess_turns = max(1, int(excess_turns))
        self._injections: list[InjectionRecord] = []
        self._loads: list[LoadRecord] = []
        self._turn: dict[str, int] = {}
        self._seq = 0

    # ---------------------------------------------------------- recording ==
    def advance_turn(self, session_id: str, turns: int = 1) -> int:
        """Advance the session's request clock; returns the new turn."""
        sid = str(session_id or '')
        current = self._turn.get(sid, 0) + max(0, int(turns))
        self._turn[sid] = current
        return current

    def record_injection(self, session_id: str, queued_skills, step_id: str,
                         fingerprint: str, *, turn: Optional[int] = None,
                         injected_at: str = '') -> InjectionRecord:
        """Store what the router offered for this step.

        Re-recording the same ``(step, fingerprint)`` is an upsert: the first turn is
        kept (it decides when the step may be called an ``excess``), the queue may be
        refreshed.  Called once per produced queue (``queue_producer.py``).
        """
        sid = str(session_id or '')
        step = _text(step_id)
        digest = _text(fingerprint)
        stamp = turn if turn is not None else self._turn.get(sid, 0)
        for index, existing in enumerate(self._injections):
            if (existing.session_id == sid and existing.step_id == step
                    and existing.fingerprint == digest):
                refreshed = InjectionRecord(
                    session_id=sid, step_id=step, fingerprint=digest,
                    queued_skills=_skills(queued_skills),
                    injected_at=existing.injected_at or injected_at or _now(),
                    turn=existing.turn, seq=existing.seq,
                )
                self._injections[index] = refreshed
                return refreshed
        self._seq += 1
        record = InjectionRecord(
            session_id=sid, step_id=step, fingerprint=digest,
            queued_skills=_skills(queued_skills),
            injected_at=injected_at or _now(),
            turn=max(0, int(stamp)), seq=self._seq,
        )
        self._injections.append(record)
        return record

    def record_load(self, session_id: str, skill_id: str,
                    via_queue: Optional[bool] = None, *,
                    loaded_at: str = '', turn: Optional[int] = None) -> LoadRecord:
        """Store a skill the agent actually loaded.

        ``via_queue=None`` derives the flag from the session's latest injection, so a
        caller that only knows the tool name cannot mislabel the event.  Called from
        the ``execute.after`` hook for skill tool calls.
        """
        sid = str(session_id or '')
        skill = _text(skill_id)
        if via_queue is None:
            latest = self._latest_injection(sid)
            via_queue = bool(latest and skill in latest.queued_skills)
        self._seq += 1
        record = LoadRecord(
            session_id=sid, skill_id=skill, loaded_at=loaded_at or _now(),
            via_queue=bool(via_queue),
            turn=max(0, int(turn if turn is not None else self._turn.get(sid, 0))),
            seq=self._seq,
        )
        self._loads.append(record)
        return record

    # ----------------------------------------------------------- reading ==
    def compute_labels(self, session_id: str, current_turn: Optional[int] = None) -> list[StepLabels]:
        """Compare injections vs loads for this session, one label set per step.

        A load belongs to the injection window it happened in: after that injection
        and before the next one.  A newer injection for a *different* step (or a new
        fingerprint) closes the old window, which is when its unloaded queue becomes
        ``excess``; the active window does not report ``excess`` yet.
        """
        sid = str(session_id or '')
        turn = self._turn.get(sid, 0) if current_turn is None else int(current_turn)
        injections = sorted(
            (record for record in self._injections if record.session_id == sid),
            key=lambda record: record.seq)
        loads = [record for record in self._loads if record.session_id == sid]

        merged: dict[str, dict] = {}
        order: list[str] = []
        for index, injection in enumerate(injections):
            next_record = injections[index + 1] if index + 1 < len(injections) else None
            end_seq = next_record.seq if next_record is not None else None
            window = [
                load for load in loads
                if load.seq > injection.seq and (end_seq is None or load.seq < end_seq)
            ]
            loaded = {load.skill_id for load in window}
            queued = list(injection.queued_skills)
            hit = [skill for skill in queued if skill in loaded]
            miss = [skill for skill in loaded if skill not in queued]
            same_offer = bool(
                next_record is not None
                and next_record.step_id == injection.step_id
                and next_record.fingerprint == injection.fingerprint)
            closed = (next_record is not None and not same_offer) or \
                (turn - injection.turn) >= self._excess_turns
            excess = [skill for skill in queued if skill not in loaded] if closed else []

            step = injection.step_id
            if step not in merged:
                merged[step] = {'hit': [], 'miss': [], 'excess': [], 'silence': False}
                order.append(step)
            bucket = merged[step]
            # One skill carries at most one label per step; the stronger evidence wins:
            # loaded-and-queued (hit) > loaded-unqueued (miss) > queued-unloaded (excess).
            for skill in hit:
                if skill not in bucket['hit']:
                    bucket['hit'].append(skill)
                if skill in bucket['miss']:
                    bucket['miss'].remove(skill)
                if skill in bucket['excess']:
                    bucket['excess'].remove(skill)
            for skill in miss:
                if skill not in bucket['hit'] and skill not in bucket['miss']:
                    bucket['miss'].append(skill)
                if skill in bucket['excess']:
                    bucket['excess'].remove(skill)
            for skill in excess:
                if skill not in bucket['hit'] and skill not in bucket['miss'] \
                        and skill not in bucket['excess']:
                    bucket['excess'].append(skill)
            if not queued and not loaded:
                bucket['silence'] = True
            elif queued or loaded:
                bucket['silence'] = False

        labels = []
        for step in order:
            bucket = merged[step]
            delta = round(
                len(bucket['hit']) * HIT_DELTA
                + len(bucket['miss']) * MISS_DELTA
                + len(bucket['excess']) * EXCESS_DELTA, 6)
            labels.append(StepLabels(
                step_id=step, hit=bucket['hit'], miss=bucket['miss'],
                excess=bucket['excess'], silence=bucket['silence'],
                weight_delta=delta))
        return labels

    def weight_delta(self, session_id: str) -> dict[str, float]:
        """Recommended weight change per skill (hit +0.05, miss -0.03, excess -0.02).

        A skill seen in several steps accumulates; a silent step contributes nothing
        because it carries no attribution.
        """
        deltas: dict[str, float] = {}
        for label in self.compute_labels(session_id):
            for skill, delta in label.skill_deltas.items():
                deltas[skill] = round(deltas.get(skill, 0.0) + delta, 6)
        return deltas

    # ----------------------------------------------------------- helpers ==
    @property
    def injections(self) -> tuple[InjectionRecord, ...]:
        return tuple(self._injections)

    @property
    def loads(self) -> tuple[LoadRecord, ...]:
        return tuple(self._loads)

    def turn_of(self, session_id: str) -> int:
        return self._turn.get(str(session_id or ''), 0)

    def sessions(self) -> list[str]:
        seen: list[str] = []
        for record in list(self._injections) + list(self._loads):
            if record.session_id not in seen:
                seen.append(record.session_id)
        return seen

    def to_dict(self) -> dict:
        return {
            'schema': SCHEMA,
            'turns': {name: self._turn.get(name, 0)
                      for name in sorted(set(self._turn) | set(self.sessions()))},
            'seq': self._seq,
            'injections': [record.to_dict() for record in self._injections],
            'loads': [record.to_dict() for record in self._loads],
        }

    @classmethod
    def from_dict(cls, payload: dict) -> 'SessionTracker':
        """Rebuild a tracker from a persisted payload; corrupt rows are skipped."""
        tracker = cls()
        if not isinstance(payload, dict):
            return tracker
        turns = payload.get('turns')
        if isinstance(turns, dict):
            for name, value in turns.items():
                try:
                    tracker._turn[str(name)] = max(0, int(value))
                except (TypeError, ValueError):
                    continue
        try:
            tracker._seq = max(0, int(payload.get('seq') or 0))
        except (TypeError, ValueError):
            tracker._seq = 0
        for row in payload.get('injections') or ():
            if isinstance(row, dict):
                tracker._injections.append(InjectionRecord.from_dict(row))
        for row in payload.get('loads') or ():
            if isinstance(row, dict):
                tracker._loads.append(LoadRecord.from_dict(row))
        return tracker

    def _latest_injection(self, session_id: str) -> Optional[InjectionRecord]:
        latest = None
        for record in self._injections:
            if record.session_id != session_id:
                continue
            if latest is None or record.seq > latest.seq:
                latest = record
        return latest


def feedback_dir(directory=None) -> Path:
    """Feedback sidecar directory: ``DOM_FEEDBACK_DIR`` or a scoped temp folder."""
    base = os.environ.get(STORE_ENV)
    if base:
        return Path(base)
    scope = hashlib.sha256(str(directory or '').encode('utf-8')).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / 'dom-feedback' / scope


class FeedbackStore:
    """Best-effort JSON sidecar so two hook processes share one session state.

    The ledger is derived data: a missing/corrupt file is an empty session, an
    unwritable path is ignored (the in-memory tracker still answers), and saves are
    atomic (temp file + ``os.replace``), so a reader never sees a half-written file.
    """

    def __init__(self, session_id: str, directory=None, root: Optional[Path] = None):
        self.session_id = str(session_id or '')
        self._root = Path(root) if root is not None else feedback_dir(directory)
        self._tracker: Optional[SessionTracker] = None

    @classmethod
    def for_session(cls, session_id: str, directory=None,
                    root: Optional[Path] = None) -> 'FeedbackStore':
        return cls(session_id, directory=directory, root=root)

    @property
    def path(self) -> Path:
        safe = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in self.session_id)[:40]
        digest = hashlib.sha256(self.session_id.encode('utf-8')).hexdigest()[:12]
        return self._root / ('session-%s-%s.json' % (safe or 'session', digest))

    def tracker(self) -> SessionTracker:
        if self._tracker is None:
            self._tracker = self._read()
        return self._tracker

    # ------------------------------------------------------------ writing ==
    def record_injection(self, queued_skills, step_id: str, fingerprint: str) -> InjectionRecord:
        """Advance one request turn and record the produced queue."""
        tracker = self.tracker()
        turn = tracker.advance_turn(self.session_id)
        record = tracker.record_injection(
            self.session_id, queued_skills, step_id, fingerprint, turn=turn)
        self.save()
        return record

    def record_load(self, skill_id: str,
                    via_queue: Optional[bool] = None) -> LoadRecord:
        tracker = self.tracker()
        record = tracker.record_load(self.session_id, skill_id, via_queue=via_queue)
        self.save()
        return record

    # ------------------------------------------------------------ reading ==
    def compute_labels(self) -> list[StepLabels]:
        return self.tracker().compute_labels(self.session_id)

    def weight_delta(self) -> dict[str, float]:
        return self.tracker().weight_delta(self.session_id)

    def save(self) -> None:
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            target = self.path
            temp = target.with_suffix('.%d.tmp' % os.getpid())
            temp.write_text(
                json.dumps(self.tracker().to_dict(), ensure_ascii=False, sort_keys=True),
                encoding='utf-8')
            os.replace(temp, target)
        except OSError:
            pass  # derived data: an unwritable sidecar must never break a hook

    # ------------------------------------------------------------ internals ==
    def _read(self) -> SessionTracker:
        if not self.session_id:
            return SessionTracker()
        try:
            payload = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError, TypeError):
            return SessionTracker()
        if not isinstance(payload, dict) or payload.get('schema') != SCHEMA:
            return SessionTracker()
        return SessionTracker.from_dict(payload)


__all__ = [
    'EXCESS_DELTA',
    'EXCESS_TURNS',
    'FEEDBACK_DELTAS',
    'FeedbackStore',
    'HIT_DELTA',
    'InjectionRecord',
    'LoadRecord',
    'MISS_DELTA',
    'SCHEMA',
    'SessionTracker',
    'StepLabels',
    'STORE_ENV',
    'feedback_dir',
]
