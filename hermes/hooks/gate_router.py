"""Gate router — tau-gate, L7 read-before-write, permission manager.

Called from the Hermes plugin's ``pre_llm_call`` hook after the DOM context is
built (or directly, when a caller already has a context).  Every gate reads its
policy from ``hermes/config/gate_policy.json``.

Tau-gate: fingerprint-based dedup of the injected block.  The fingerprint is
the same six-dimensional ``BlockFingerprint`` the skill pipeline renders:
``step_id, cap_set, category_hint, markers, plan_version, index_digest``.  A
dedup hit suppresses the block without clearing the session state — clearing it
on a hit made the next turn re-inject the same block (oscillation).

L7 gate: read-before-write guard.  When claim ids are available (explicit
``claim_ids`` or UUIDs in the user message) the gate probes the run database's
``read_receipts`` table for this session.  Without ids it stays advisory: a
keyword scan warns before a write, but never blocks a turn.

Permission manager: the queue is filtered only when
``permission_gate.enforce`` is true.  The default is advisory: disallowed
skills are counted (``perm_deny``) but kept, so a missing assignment never
silently removes a useful skill.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]          # hermes/
CONFIG = ROOT / "config"

from ..engine.step_registry import BlockFingerprint
from .skill_queue_producer import produce

# ---------------------------------------------------------------------------
# Tau-gate: per-session BlockFingerprint state
# ---------------------------------------------------------------------------

_session_fingerprints: dict[str, BlockFingerprint] = {}


def tau_check_fingerprint(fp: BlockFingerprint, session_id: str = "") -> bool:
    """Return True when this fingerprint should be emitted (not a dedup hit).

    ``BlockFingerprint.should_reemit`` compares all six material dimensions;
    ``advance`` carries the idle counter.  The state is always updated — a
    dedup hit must not erase what the session has already seen.
    """
    if fp is None:
        return True
    previous = _session_fingerprints.get(session_id)
    should_emit = fp.should_reemit(previous)
    _session_fingerprints[session_id] = fp.advance(previous)
    return should_emit


def tau_clear_session(session_id: str) -> None:
    """Forget one session's fingerprint (session start / explicit reset)."""
    _session_fingerprints.pop(session_id, None)


def tau_clear_all() -> None:
    """Forget every session's fingerprint (tests / host reload)."""
    _session_fingerprints.clear()


def tau_peek(session_id: str = "") -> BlockFingerprint | None:
    """Read-only view of the last fingerprint for a session."""
    return _session_fingerprints.get(session_id)


# ---------------------------------------------------------------------------
# L7 gate: read-before-write
# ---------------------------------------------------------------------------

L7_BLOCK_WORDS = {"claim", "admit", "update", "overwrite"}
_WRITE_INTENT_RE = re.compile(
    r"\b(?:dom_(?:claim|update|annotate)|claim|admit|update|overwrite|write|record|"
    r"запиш\w*|обнов\w*|перезапиш\w*|сохран\w*)\b",
    re.IGNORECASE,
)
_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)


def l7_check(
    user_message: str,
    enabled: bool = True,
    session_id: str = "",
    claim_ids: list[str] | None = None,
    db_path: str | os.PathLike[str] | None = None,
) -> str | None:
    """Return None (pass) or an L7 warning string.

    With claim ids and a session id the database probe is authoritative: a
    missing ``read_receipts`` row is a warning, a complete set is a pass.
    Without ids the check is advisory (keyword scan), because a pre-LLM hook
    cannot know which claims a later tool call will touch.
    """
    if not enabled or not user_message.strip():
        return None

    ids = [str(item).strip() for item in (claim_ids or []) if str(item).strip()]
    if not ids:
        ids = _UUID_RE.findall(user_message)
    if ids and session_id:
        missing = _unread_claims(session_id, ids, db_path=db_path)
        if missing is not None:
            if missing:
                shown = ", ".join(missing[:3])
                more = "" if len(missing) <= 3 else f" (+{len(missing) - 3} more)"
                return (
                    "⚠ L7 gate: claim(s) %s%s were not read in this session. "
                    "Call dom_find / dom_claim_versions before writing." % (shown, more)
                )
            return None

    if _WRITE_INTENT_RE.search(user_message):
        return (
            "⚠ L7 gate: user message contains write keywords (claim/admit/update). "
            "Consider calling dom_find first for the current state before writing."
        )
    return None


def _unread_claims(
    session_id: str,
    claim_ids: list[str],
    db_path: str | os.PathLike[str] | None = None,
) -> list[str] | None:
    """Claim ids without a read receipt for this session, or None if unprovable."""
    db = Path(db_path) if db_path is not None else _db_path()
    if db is None or not Path(db).is_file():
        return None  # no database: the probe cannot prove a miss, fail open
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % Path(db).as_posix(), uri=True, timeout=2)
        try:
            missing: list[str] = []
            for claim_id in claim_ids:
                row = conn.execute(
                    "SELECT 1 FROM read_receipts WHERE session_id=? AND claim_id=? LIMIT 1",
                    (session_id, claim_id),
                ).fetchone()
                if row is None:
                    missing.append(claim_id)
            return missing
        finally:
            conn.close()
    except sqlite3.Error:
        return None


def _db_path() -> Path | None:
    """Locate the run database: DOM_DIRECTORY, project fallback, then cwd."""
    candidates: list[Path] = []
    directory = os.environ.get("DOM_DIRECTORY")
    if directory:
        candidates.append(Path(directory) / "dom.sqlite3")
    project = os.environ.get("HERMES_PROJECT_DIR") or os.environ.get("OPENCODE_PROJECT_DIR")
    if project:
        candidates.append(Path(project) / ".dom-memory" / "main" / "dom.sqlite3")
    candidates.append(Path.cwd() / ".dom-memory" / "main" / "dom.sqlite3")
    for path in candidates:
        if path.is_file():
            return path
    return None


# ---------------------------------------------------------------------------
# Permission manager
# ---------------------------------------------------------------------------

_PERM_CACHE: dict[str, list[str]] = {}


def permission_allowed(skill_id: str, task_id: str = "", enabled: bool = True) -> bool:
    """Check if skill_id is in the allow-list for the current task.

    Reads ``skill_assignments.json``.  Caches per task.  Fail-open: a missing
    or broken config never denies a skill.
    """
    if not enabled:
        return True

    if task_id and task_id in _PERM_CACHE:
        return skill_id in _PERM_CACHE[task_id]

    try:
        assignments = _load_json("skill_assignments.json")
        defaults = assignments.get("default_skills", [])
        per_task = assignments.get("assignments", {})
        allowed = set(defaults)

        if task_id:
            task_allowed = per_task.get(task_id, [])
            if isinstance(task_allowed, str):
                task_allowed = [task_allowed]
            allowed.update(task_allowed)
            _PERM_CACHE[task_id] = list(allowed)

        return skill_id in allowed
    except Exception:
        return True  # fail open


def permission_clear() -> None:
    _PERM_CACHE.clear()


# ---------------------------------------------------------------------------
# Combined gate runner
# ---------------------------------------------------------------------------


def run_gates(
    user_message: str,
    dom_context: str,
    session_id: str = "",
    is_first_turn: bool = False,
    claim_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Run tau-gate, L7 and the permission manager over one turn.

    Returns:
        ``inject``       — context to inject (empty when deduped)
        ``warnings``     — gate warnings (not part of ``inject``)
        ``blocked``      — True when L7 warned (advisory by contract)
        ``gate_stats``   — tau_dedup / l7_warn / perm_deny / skill_queue
        ``queue``        — selected skill ids (after the enforce filter)
    """
    policy = _gate_policy()
    tau_enabled = bool((policy.get("tau_gate") or {}).get("enabled", True))
    l7_enabled = bool((policy.get("l7_gate") or {}).get("enabled", True))
    perm_cfg = policy.get("permission_gate") or {}
    perm_enabled = bool(perm_cfg.get("enabled", True))
    perm_enforce = bool(perm_cfg.get("enforce", False))

    stats: dict[str, int] = {"tau_dedup": 0, "l7_warn": 0, "perm_deny": 0, "skill_queue": 0}
    turn_started = time.monotonic()
    warnings: list[str] = []

    # 1. Produce the step/queue once; its fingerprint is the tau identity.
    produced = None
    fingerprint = None
    if dom_context:
        try:
            produced = produce(dom_context)
        except Exception as exc:  # advisory: a broken producer never blocks
            print("[gate_router] producer: %s: %s" % (type(exc).__name__, str(exc)[:200]), file=sys.stderr)
            produced = None
        if produced is not None:
            step = produced["step"]
            fingerprint = BlockFingerprint.from_step(
                step,
                produced["result"].get("index_digest", ""),
                plan_version=step.plan_version,
            )
        else:
            fingerprint = _context_fingerprint(dom_context)

    # 2. Tau-gate: suppress the block on an unchanged fingerprint.
    if dom_context and tau_enabled:
        if not tau_check_fingerprint(fingerprint, session_id):
            stats["tau_dedup"] = 1
            dom_context = ""
            produced = None

    # 3. Skill queue + permission manager.
    queue: list[str] = []
    queue_block = ""
    if dom_context and produced is not None:
        queue = list(produced["queue"])
        queue_block = produced["block"] if (queue or produced["result"].get("missing_caps")) else ""

        if queue and perm_enabled:
            task_id = produced["step"].step_id
            allowed = [skill for skill in queue if permission_allowed(skill, task_id=task_id, enabled=True)]
            stats["perm_deny"] = len(queue) - len(allowed)
            if perm_enforce:
                denied = [skill for skill in queue if skill not in allowed]
                for skill in denied:
                    record(skill, "block", session_id, message="permission gate: not assigned")
                if not allowed:
                    queue = []
                    queue_block = ""
                elif allowed[0] != queue[0]:
                    # The rendered block is built around the top skill; never
                    # inject a block whose primary instruction is denied.
                    queue = allowed
                    queue_block = ""
                else:
                    queue = allowed

        # emit_miss journal (F-001/W2): the queue-coverage denominator.  These are
        # the "should have been queued but were not" events the metrics used to be
        # blind to; distinct inject_miss events are the denominator of queue_hit_rate.
        if produced is not None:
            missing = produced.get("result", {}).get("missing_caps") or []
            if not queue and missing:
                for cap in list(missing)[:6]:
                    record("emit_miss:" + str(cap), "inject_miss", session_id,
                             message="queue empty, cap not covered")
            elif not queue:
                record("emit_miss:queue_empty", "inject_miss", session_id,
                         message="queue empty, no declared caps")
            elif missing:
                for cap in list(missing)[:6]:
                    record("emit_miss:" + str(cap), "inject_miss", session_id,
                             message="cap not covered by queue")
        if queue or queue_block:
            stats["skill_queue"] = len(queue)
            if session_id:
                for skill in queue:
                    record(str(skill), "inject", session_id)
            record(
                "skill_queue",
                "inject",
                session_id,
                message="queue built: %d item(s)" % len(queue),
                duration_ms=round((time.monotonic() - turn_started) * 1000, 1),
            )

    # 4. L7 gate (advisory unless the database probe proves a miss).
    l7_warning = l7_check(
        user_message,
        enabled=l7_enabled,
        session_id=session_id,
        claim_ids=claim_ids,
    )
    _WRITE_INTENT_PATTERNS = (
        "запиш", "внес", "обнов", "создай", "добавь", "внеси", "объяви", "зафиксируй",
        "запиши клайм", "сделай клайм", "write a claim", "make a claim", "claim now",
        "claim with", "add the claim", "admit the claim", "update the claim",
        "update the branch", "обнови ветку", "обнови клайм", "внеси клайм", "запиши в память")

    def _write_intent(message: str) -> bool:
        """L7 decides on write INTENT, not on noun occurrence (audit reports about
        claims/admit/update are discussion, not a write)."""
        low = (message or "").lower()
        return any(p in low for p in _WRITE_INTENT_PATTERNS)

    if l7_warning and _write_intent(user_message):
        stats["l7_warn"] = 1
        # advisory lives in gate_stats + feedback event ONLY — never in the host
        # warnings list (the string reached some hosts as a session blocker).
        record("l7_gate", "advisory", session_id, message=l7_warning[:120])
    elif l7_warning:
        stats["l7_warn_silent"] = 1  # keyword hit, no write intent; no feedback line, no block

    if stats["tau_dedup"]:
        record("tau_gate", "skip", session_id, message="dedup hit, context suppressed")

    # 5. Observability: one snapshot per turn (prefetch window is session-bound:
    # next:/then:/future: titles parsed from the rendered block).
    predicted_rows = [ln.strip() for ln in (produced.get('block') or '').splitlines()
                      if ln.strip().lower().startswith(('next:', 'then:', 'future:'))] if produced else []
    queue_meta = [
        {"skill": skill_id, "confidence": 0.5, "reason": "select_step"}
        for skill_id in queue
    ]
    try:
        capture_snapshot(
            session_id=session_id,
            turn_id=os.environ.get("HERMES_TURN_ID", ""),
            user_message=user_message,
            dom_context=dom_context,
            gate_warnings=warnings,
            gate_stats=stats,
            skill_queue=queue_meta or None, next_steps=predicted_rows or None,
            is_first_turn=is_first_turn,
        )
    except Exception:
        pass  # non-fatal

    inject_parts = [part for part in (dom_context, queue_block) if part]
    return_value = {
        "inject": "\n\n".join(inject_parts),
        "warnings": warnings,
        "blocked": False,  # L7 advisory never blocks a session turn
        "gate_stats": stats,
        "queue": queue,
        "predicted_next": predicted_rows,
        "phase": _phase_word(user_message or ""),
    }
    return return_value


def _phase_word(text: str) -> str:
    first = (text or "").strip().split(" ", 1)[0].strip(",;:!?()[]{}'\"«»—–-…").lower()
    return first or "unknown"


def _context_fingerprint(dom_context: str) -> BlockFingerprint:
    """Fingerprint for a brief with no parseable step (still dedups)."""
    digest = hashlib.sha256(dom_context.encode("utf-8")).hexdigest()
    return BlockFingerprint(
        step_id="context:" + digest[:16],
        cap_set=frozenset(),
        category_hint="",
        markers=frozenset(),
        plan_version=_plan_version(dom_context),
        index_digest=digest,
    )


def _plan_version(text: str) -> int:
    match = re.search(r"(?:\bplan|\bПЛАН)\s+r(\d+)", text or "", re.IGNORECASE)
    return int(match.group(1)) if match else 0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_DEFAULT_POLICY: dict[str, Any] = {
    "tau_gate": {"enabled": True, "dedup_window_s": 3600},
    "l7_gate": {"enabled": True, "read_before_write": True},
    "permission_gate": {"enabled": True, "dynamic_allow": True, "enforce": False},
}


def _gate_policy() -> dict[str, Any]:
    data = _load_json("gate_policy.json")
    return data if isinstance(data, dict) and data else dict(_DEFAULT_POLICY)


def _load_json(name: str) -> dict[str, Any]:
    p = CONFIG / name
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _default_config() -> None:
    """Ensure gate_policy.json exists; never overwrite a user's policy."""
    path = CONFIG / "gate_policy.json"
    if path.exists():
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(_DEFAULT_POLICY, indent=2), encoding="utf-8")
    except OSError:
        pass


# Late imports keep the tau helpers importable even if feedback/observability
# cannot load (a broken sidecar must not break the gate itself).
from .feedback_record import record  # noqa: E402
from .observability import capture_snapshot  # noqa: E402

# Bootstrap
_default_config()


def rivulet_turn(dom_context: str, session_id: str = "", user_message: str = "",
                   is_first_turn: bool = False, claim_ids=None) -> dict:
    """The single connected rivulet of one turn (nothing left dangling).

    brief -> producer (CURRENT + ДАЛЕЕ levels 1-4 + select_step, group weights read by
    env path) -> tau/L7/permission gates -> per-skill inject records (feedback.jsonl +
    learner moves group weights) -> observability snapshot (predicted_next, phase, gate
    stats) -> returned dict.  Every writer has a reader on the same path: queue is read
    by run_gates' own inject, group weights are read by select_step next turn, snapshot
    is read by metrics.load_events, tau fingerprint is read by next turn's gate, stamp is
    the durable ingest guard.  Nothing hangs off the pipeline writing without a reader.

    Returns the run_gates dict plus 'predicted_next'/'phase' and the snapshot file path.
    """
    if not dom_context:
        try:
            from .llm_context import build_context

            ctx = build_context(user_message=user_message, session_id=session_id,
                                is_first_turn=is_first_turn, directory=None, plan_dir=None,
                                apply_gates=False)
            dom_context = ctx.get("dom_context", "")
        except Exception:
            pass  # context builder failure never blocks the turn
    result = run_gates(user_message=user_message or "status", dom_context=dom_context,
                       session_id=session_id, is_first_turn=is_first_turn,
                       claim_ids=claim_ids)
    return result
