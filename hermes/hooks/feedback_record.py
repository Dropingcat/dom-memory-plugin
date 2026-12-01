"""Feedback recording — log every skill load/use event for observability.

Writes structured JSONL records to hermes/config/feedback.jsonl (or an
enabled log path).  Each record captures: timestamp, session_id, skill_id,
action (load/invoke/block/error), duration_ms, message.

Called from gate_router after permission checks, and from the Hermes plugin
hook after gate processing.  Also provides query/aggregation for monitoring.
"""
from __future__ import annotations

import json
import os
import time
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]          # hermes/
_FEEDBACK_LOG = ROOT / "config" / "feedback.jsonl"

# AQ500 mini-learner: in-memory per-session queue of the skills the router
# injected.  A later "load"/"invoke" for a queued skill is a hit, otherwise a
# miss; both are written back as feedback events and move the persisted
# GroupSelector weight (decay 0.98, clip 0..1).  Never blocks the host turn.
_SESSION_QUEUES: dict[str, set[str]] = {}
_LEARNED_TOTALS = {"hit": 0, "miss": 0}

def _log_path_for(session_id: str) -> Path:
    """Per-session journal (F-004): feedback.<session_id>.jsonl beside the base log.
    Empty session -> base log (host-wide fallback and test seam)."""
    base = Path(_FEEDBACK_LOG)
    return base.parent / ("feedback." + session_id + ".jsonl") if session_id else base


def _learn_skill_category(skill_id: str) -> str:
    """Curated card category for a skill, else ``general``."""
    try:
        cards_path = ROOT / "engine" / "skills.card.json"
        payload = json.loads(cards_path.read_text(encoding="utf-8"))
        for card in (payload.get("cards") if isinstance(payload, dict) else payload) or ():
            if isinstance(card, dict) and str(card.get("id") or "") == skill_id:
                return str(card.get("category") or "general")
    except (OSError, ValueError, TypeError):
        pass
    return "general"


def _injects_for(session_id: str) -> set[str]:
    """Queued skills for a session: in-memory set first, then the tail of the
    feedback log (a load/invoke often arrives in a *later* process than the
    inject that built the queue — the log is the only durable bridge).
    """
    queued: set[str] = set(_SESSION_QUEUES.get(session_id, ()))
    if queued:
        return queued
    try:
        sess_log = _log_path_for(session_id)
        paths = [sess_log] if (session_id and sess_log.exists()) else []
        if _FEEDBACK_LOG.exists() and _FEEDBACK_LOG not in paths:
            paths.append(_FEEDBACK_LOG)
        lines: list[str] = []
        for log_path in paths:
            lines.extend(log_path.read_text(encoding="utf-8").splitlines()[-8000:])
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except (ValueError, TypeError):
                continue
            if rec.get("session_id") == session_id and rec.get("action") == "inject":
                skill = str(rec.get("skill") or "").strip()
                if skill:
                    queued.add(skill)
    except OSError:
        pass
    return queued


def _learn_from_event(skill_id: str, action: str, session_id: str) -> None:
    """Fail-open outcome learner: hit/miss from inject→load/invoke, weight update.

    Cross-process: the inject that built the queue may have run in an earlier
    process, so the inject set is rebuilt from the feedback log tail when the
    in-memory set is empty.
    """
    if not skill_id or not session_id:
        return
    try:
        if action == "inject":
            _SESSION_QUEUES.setdefault(session_id, set()).add(skill_id)
            if len(_SESSION_QUEUES) > 64:
                _SESSION_QUEUES.pop(next(iter(_SESSION_QUEUES)))
            return
        if action not in ("load", "invoke"):
            return
        queued = _injects_for(session_id)
        hit = skill_id in queued
        _LEARNED_TOTALS["hit" if hit else "miss"] += 1
        try:
            _FEEDBACK_LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(_FEEDBACK_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
                                    "skill": skill_id, "action": "hit" if hit else "miss",
                                    "session_id": session_id, "duration_ms": 0.0,
                                    "message": "learned outcome", "principal": "feedback_record"},
                                   ensure_ascii=False) + "\n")
            _log_path_for(session_id).parent.mkdir(parents=True, exist_ok=True)
            with open(_log_path_for(session_id), "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
                                    "skill": skill_id, "action": "hit" if hit else "miss",
                                    "session_id": session_id, "duration_ms": 0.0,
                                    "message": "learned outcome", "principal": "feedback_record"},
                                   ensure_ascii=False) + "\n")
        except OSError:
            pass
        try:
            from hermes.engine.skill_group import GroupSelector
            from hermes.engine.skill_markers import CATEGORIES

            GroupSelector(CATEGORIES, weights_path=Path(os.environ.get("HERMES_GROUP_WEIGHTS") or str(Path(__file__).resolve().parents[1] / "config" / "group_weights.json"))).record_outcome(
                _learn_skill_category(skill_id), skill_id, hit)
        except Exception:
            pass  # weights are derived data; never break the host
    except Exception:
        pass


def record(
    skill_id: str,
    action: str,
    session_id: str = "",
    duration_ms: float = 0.0,
    message: str = "",
    principal: str = "",
) -> dict[str, Any]:
    """Log one skill event to the JSONL file.

    Args:
        skill_id: The skill name (e.g. "dom-memory", "sqlite-migration").
        action: One of "load", "invoke", "block", "error", "inject", "skip".
        session_id: Current session id.
        duration_ms: How long the operation took (0 for synchronous).
        message: Optional human-readable description.
        principal: Who performed the action.

    Returns:
        The logged record dict.
    """
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
        "skill": skill_id,
        "action": action,
        "session_id": session_id or os.environ.get("HERMES_SESSION_ID", ""),
        "duration_ms": round(duration_ms, 1),
        "message": message[:200] if message else "",
        "principal": principal or os.environ.get("HERMES_PRINCIPAL", "agent"),
    }

    try:
        _FEEDBACK_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(_FEEDBACK_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        sid = entry.get("session_id", "")
        if sid:
            _log_path_for(sid).parent.mkdir(parents=True, exist_ok=True)
            with open(_log_path_for(sid), "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass  # non-fatal

    try:
        _learn_from_event(entry["skill"], action, entry["session_id"])
    except Exception:
        pass  # the learner is advisory; a turn must never fail on it

    return entry


def query(
    skill_id: str | None = None,
    action: str | None = None,
    limit: int = 20,
    include_internal: bool = False,
) -> list[dict[str, Any]]:
    """Query recent feedback records.  Returns newest first.

    ``include_internal=False`` (default) hides the learner outcome lines
    (``hit``/``miss``) so callers see skill events only.
    """
    if not _FEEDBACK_LOG.exists():
        return []

    records: list[dict[str, Any]] = []
    try:
        with open(_FEEDBACK_LOG, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not include_internal and rec.get("action") in ("hit", "miss"):
                    continue
                if skill_id and rec.get("skill") != skill_id:
                    continue
                if action and rec.get("action") != action:
                    continue
                records.append(rec)
                if len(records) >= limit * 2:  # read enough to reverse
                    break
    except OSError:
        return []

    records.reverse()
    return records[:limit]


def stats(
    session_id: str | None = None,
) -> dict[str, Any]:
    """Aggregate stats: counts per action, top skills, session totals."""
    if not _FEEDBACK_LOG.exists():
        return {"total": 0, "by_action": {}, "top": []}

    action_counts: dict[str, int] = {}
    skill_counts: dict[str, int] = {}
    total = 0

    try:
        with open(_FEEDBACK_LOG, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("action") in ("hit", "miss"):
                    continue  # learner outcome lines are not skill events
                if session_id and rec.get("session_id") != session_id:
                    continue
                total += 1
                act = rec.get("action", "?")
                action_counts[act] = action_counts.get(act, 0) + 1
                sk = rec.get("skill", "?")
                skill_counts[sk] = skill_counts.get(sk, 0) + 1
    except OSError:
        pass

    top = sorted(skill_counts.items(), key=lambda x: -x[1])[:5]
    return {
        "total": total,
        "by_action": action_counts,
        "top": [{"skill": s, "count": c} for s, c in top],
    }


def clear() -> None:
    """Truncate the feedback log."""
    try:
        _FEEDBACK_LOG.write_text("", encoding="utf-8")
    except OSError:
        pass