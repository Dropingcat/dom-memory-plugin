"""Observability — JSONL context snapshots for Hermes-side DOM pipeline.

Captures per-turn snapshots: build_context output, gate decisions, skill queue,
token estimates.  Written to hierarchical JSONL files in the configured runtime
directory (hermes/config/observability/ by default).

Integrated into gate_router.run_gates() for automatic capture on every turn.
"""
from __future__ import annotations

import gzip
import json
import os
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
_OBS_DIR = ROOT / "config" / "observability"


def _ensure_dir() -> Path:
    d = _OBS_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _session_file(session_id: str) -> Path:
    """One JSONL file per session, auto-rotated at 500 records."""
    stamp = time.strftime("%Y%m%d")
    # Use session prefix or "anon"
    prefix = (session_id or "anon")[:24]
    return _ensure_dir() / f"obs-{stamp}-{prefix}.jsonl"


def _first_word(text: str) -> str:
    stripped = text.strip()
    if not stripped:
        return ""
    return stripped.split(" ", 1)[0].strip(".,;:!?()[]{}'\"«»—–-…").lower()


def capture_snapshot(
    session_id: str,
    turn_id: str,
    user_message: str = "",
    dom_context: str = "",
    gate_warnings: list[str] | None = None,
    gate_stats: dict[str, int] | None = None,
    skill_queue: list[dict[str, Any]] | None = None,
    is_first_turn: bool = False,
    model: str = "",
    next_steps: list[str] | None = None,
) -> dict[str, Any]:
    """Record one turn's observability snapshot.

    Args:
        session_id: Hermes session id.
        turn_id: Turn sequence id.
        user_message: The user's message (truncated to 200 chars).
        dom_context: The DOM context that was injected.
        gate_warnings: Gate warnings emitted this turn.
        gate_stats: Gate hit counters.
        skill_queue: Skill queue if built.
        is_first_turn: True for first turn of session.
        model: Model name used this turn.
        next_steps: Parsed following-step titles (prefetch window, session-bound).

    Returns:
        The snapshot dict that was written.
    """
    snapshot = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
        "session_id": session_id or "",
        "turn_id": turn_id or "",
        "is_first_turn": is_first_turn,
        "model": model or os.environ.get("HERMES_MODEL", ""),
        "user_message_len": len(user_message or ""),
        "user_message_preview": (user_message or "")[:200],
        "user_phase": _first_word(user_message or ""),
        "predicted_next": list(next_steps or ()),
        "dom_context_len": len(dom_context or ""),
        "dom_context_preview": (dom_context or "")[:200],
        "gate_warnings": gate_warnings or [],
        "gate_stats": gate_stats or {},
        "skill_queue": skill_queue or [],
    }

    try:
        path = _session_file(session_id)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(snapshot, ensure_ascii=False) + "\n")
    except OSError:
        pass  # non-fatal

    return snapshot


def query(
    session_id: str | None = None,
    limit: int = 50,
    since_hours: float = 0,
) -> list[dict[str, Any]]:
    """Query recent snapshots. Newest first."""
    obs_dir = _ensure_dir()
    if not obs_dir.exists():
        return []

    files = sorted(obs_dir.glob("obs-*.jsonl"), reverse=True)
    if session_id:
        files = [f for f in files if session_id[:24] in f.name]

    records: list[dict[str, Any]] = []
    cutoff = 0.0
    if since_hours > 0:
        cutoff = time.time() - since_hours * 3600

    for fpath in files:
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if cutoff > 0:
                        try:
                            rts = time.mktime(
                                time.strptime(rec.get("ts", ""), "%Y-%m-%dT%H:%M:%S")
                            )
                            if rts < cutoff:
                                continue
                        except (ValueError, OSError):
                            pass
                    records.append(rec)
                    if len(records) >= limit:
                        break
        except OSError:
            continue
        if len(records) >= limit:
            break

    records.reverse()
    return records[:limit]


def stats() -> dict[str, Any]:
    """Aggregate stats over all snapshots."""
    obs_dir = _ensure_dir()
    if not obs_dir.exists():
        return {"total_snapshots": 0, "sessions": {}, "gates": {}}

    total = 0
    sessions: dict[str, int] = {}
    gates_total: dict[str, int] = {}

    for fpath in sorted(obs_dir.glob("obs-*.jsonl"), reverse=True):
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    total += 1
                    sid = rec.get("session_id", "?")[:16]
                    sessions[sid] = sessions.get(sid, 0) + 1
                    gate_stats = rec.get("gate_stats", {})
                    if isinstance(gate_stats, dict):
                        for k, v in gate_stats.items():
                            gates_total[k] = gates_total.get(k, 0) + v
        except OSError:
            continue
        if len(sessions) >= 20 and total >= 500:
            break

    return {
        "total_snapshots": total,
        "unique_sessions": len(sessions),
        "sessions": sessions,
        "gates": gates_total,
    }