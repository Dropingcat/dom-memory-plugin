"""Read-only project metrics for the Hermes side of the DOM pipeline.

Mirrors the metric contract of ``opencode/monitor/metrics.py`` (master-plan AQ400):
operational counters, *computational* aggregates (tau-gate efficiency, skill-queue
hit rate, skills-reduction, average hook duration, phase-unknown rate) and
strategic 30-day trends — but reading the artifacts the Hermes hook actually
writes: ``hermes/config/observability/obs-*.jsonl`` per-turn snapshots and
``hermes/config/feedback.jsonl`` skill events.  Nothing is stored separately and
nothing here writes; the metric dynamics are a pure function of the raw events
on every call.

Every missing denominator yields ``None`` (like the opencode side): a gap is
``None``, never a fabricated zero.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]          # hermes/
OBS_DIR = ROOT / "config" / "observability"
FEEDBACK_LOG = ROOT / "config" / "feedback.jsonl"

PHASE_UNKNOWN = "unknown"
HISTORY_DAYS = 30


def _run_dir(explicit: str | os.PathLike[str] | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    env = (os.environ.get("DOM_DIRECTORY") or os.environ.get("HERMES_PROJECT_DIR") or os.getcwd())
    return Path(env).expanduser()


def _read_jsonl(directory: Path, pattern: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    try:
        files = sorted(Path(directory).glob(pattern))
    except OSError:
        return rows
    for path in files:
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                if isinstance(data, dict):
                    rows.append(data)
        except (OSError, ValueError):
            continue
    return rows


def _snapshot_events(directory: Path) -> list[dict[str, Any]]:
    return _read_jsonl(directory, "obs-*.jsonl")


def _feedback_events(directory: Path) -> list[dict[str, Any]]:
    path = Path(directory) / "feedback.jsonl"
    if not path.is_file():
        return []
    out = []
    try:
        for p in sorted(Path(directory).glob("feedback*.jsonl")):
            if p.is_file():
                out.extend(_read_jsonl(directory, p.name))
    except OSError:
        pass
    return out


def _as_num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator > 0 else None


def _tau_counts(events: list[dict[str, Any]]) -> tuple[int, int]:
    """(idle, emit): a tau-gate dedup hit (``tau_gate``/``skip``) is an idle
    re-issue; any other injected skill event is an emit.
    """
    idle = sum(1 for e in events if e.get("skill") == "tau_gate" and e.get("action") == "skip")
    emit = sum(1 for e in events
               if e.get("action") in ("inject", "load", "invoke") and e.get("skill") not in ("tau_gate", "l7_gate"))
    return idle, emit


def _learned_counts(events: list[dict[str, Any]]) -> tuple[int, int]:
    hits = sum(1 for e in events if e.get("action") == "hit")
    misses = sum(1 for e in events if e.get("action") == "miss")
    return hits, misses


def _queue_counts(events: list[dict[str, Any]]) -> tuple[int, int]:
    """(queued, injected_distinct): how much of what was injected the router had
    in the queue (queue coverage; a hit-rate proxy while load records are absent).
    """
    inject_skills = {str(e.get("skill") or "") for e in events if e.get("action") == "inject"}
    inject_skills.discard("")
    queued = {str(e.get("skill") or "") for e in events if e.get("action") == "inject" and e.get("skill")}
    queued.discard("")
    if not inject_skills:
        return 0, 0
    return len(queued), len(inject_skills)


def _phase_of(event: dict[str, Any]) -> str:
    """First content word of the turn's user message — the AQ600 phase signal."""
    text = str(event.get("user_message_preview") or event.get("user_message") or "")
    first = text.strip().split(" ", 1)[0].strip(".,;:!?()[]{}'\"«»—–-…").lower() if text.strip() else ""
    return first or PHASE_UNKNOWN


def _phase_counts(events: list[dict[str, Any]]) -> tuple[int, int]:
    unknown = sum(1 for e in events if _phase_of(e) == PHASE_UNKNOWN)
    return unknown, len(events)


def _emit_miss_counts(events: list[dict]) -> tuple[int, int]:
    """(missing_events, distinct_missing): F-001 journal denominator.

    emit_miss events are written by the gate router when a declared cap was not
    covered by the queue (queue empty -> per-cap + queue_empty marker; queue
    non-empty -> per-cap).  They are the only truthful "missed emit" signal:
    inject events exist only for queue members by construction.
    """
    missing = [str(e.get("skill") or "").strip() for e in events
               if e.get("action") == "inject_miss" and str(e.get("skill") or "").strip()]
    return len(missing), len(set(missing))


def _skills_reduction(events: list[dict[str, Any]]) -> float | None:
    """queued distinct skills / distinct injected skills — how much the router
    shrank the corpus to the queue. None while nothing has been injected.
    """
    queued = {str(e.get("skill") or "") for e in events if e.get("action") == "inject"}
    seen = {str(e.get("skill") or "") for e in events}
    queued.discard(""); seen.discard("")
    if not seen:
        return None
    return _ratio(len(queued), len(seen))


def _avg_hook_ms(events: list[dict[str, Any]]) -> float | None:
    durations = [float(e.get("duration_ms") or 0) for e in events
                 if e.get("action") in ("inject", "load", "invoke") and e.get("duration_ms")]
    durations = [d for d in durations if d > 0]
    if not durations:
        return None
    return round(sum(durations) / len(durations), 1)


def _operational(directory: Path | None = None) -> dict[str, Any]:
    directory = directory or _run_dir(None)
    snaps = _snapshot_events(directory)
    feed = _feedback_events(directory)
    tau_hits = sum(int(s.get("gate_stats", {}).get("tau_dedup", 0) or 0)
                   for s in snaps if isinstance(s.get("gate_stats"), dict))
    return {
        "turns": len(snaps),
        "tau_dedup_hits": tau_hits,
        "l7_warnings": sum(1 for s in snaps
                           if isinstance(s.get("gate_warnings"), list) and len(s["gate_warnings"]) > 0),
        "feedback_records": len(feed),
    }


def get_computational(directory: Path | None = None,
                      events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """The AQ400.3 computational aggregates from raw turn events (read-only)."""
    directory = directory or _run_dir(None)
    joined = list(events) if events is not None else _feedback_events(directory) + _snapshot_events(directory)
    idle, emit = _tau_counts(joined)
    queued, inject_distinct = _queue_counts(joined)
    misses, miss_distinct = _emit_miss_counts(joined)
    learned_hits, learned_misses = _learned_counts(joined)
    unknown, classified = _phase_counts(joined)
    hit_rate = _ratio(learned_hits, learned_hits + learned_misses)
    if queued + miss_distinct > 0:
        coverage_with_misses = _ratio(queued, queued + miss_distinct)
    else:
        coverage_with_misses = None
    return {
        "tau_gate_efficiency": _ratio(idle, idle + emit),
        "tau_gate_idle": idle,
        "tau_gate_emit": emit,
        "skills_reduction_pct": _skills_reduction(joined),
        "queue_coverage": _ratio(queued, inject_distinct) if inject_distinct else None,
        "queue_hit_rate": coverage_with_misses,
        "emit_miss_events": misses,
        "phase_unknown_rate": _ratio(unknown, classified) if classified else None,
        "avg_hook_duration_ms": _avg_hook_ms(joined),
    }


def _date_key(event: dict[str, Any]) -> str:
    ts = str(event.get("ts") or "")
    return ts[:10] or "unknown"


def _trend(rows: list[dict[str, Any]], key: str) -> list[tuple[str, float | None]]:
    return [(r["date"], r.get(key)) for r in rows if r.get(key) is not None]


def get_strategic(directory: Path | None = None, history_days: int = HISTORY_DAYS) -> dict[str, Any]:
    """AQ400.4-style trends over per-day computational aggregates."""
    directory = directory or _run_dir(None)
    events = _feedback_events(directory) + _snapshot_events(directory)
    buckets: dict[str, list[dict[str, Any]]] = {}
    for event in events:
        buckets.setdefault(_date_key(event), []).append(event)

    rows: list[dict[str, Any]] = []
    for day in sorted(buckets)[-history_days:]:
        rows.append({"date": day, **get_computational(directory, events=buckets.get(day, []))})

    return {
        "window_days": len(rows),
        "tau_efficiency_trend": _trend(rows, "tau_gate_efficiency"),
        "skills_reduction_trend": _trend(rows, "skills_reduction_pct"),
        "queue_hit_rate_trend": _trend(rows, "queue_hit_rate"),
        "phase_unknown_trend": _trend(rows, "phase_unknown_rate"),
    }


def get_metrics(directory: Path | None = None) -> dict[str, Any]:
    """One call: operational + computational + strategic (``GET /api/metrics`` parity)."""
    directory = directory or _run_dir(None)
    return {
        "operational": _operational(directory),
        "computational": get_computational(directory),
        "strategic": get_strategic(directory),
    }


def load_events(directory: str | os.PathLike[str] | None = None) -> list[dict[str, Any]]:
    """All raw turn events (observability snapshots + feedback records) for a run dir.

    G1 parity-source knob: HERMES_PARITY_EXTRA_DIRS (os.pathsep-separated) adds extra
    event directories (e.g. the opencode tree's observability + feedback journals) so
    the aggregator sees BOTH trees as one pool for the parity line of the livetest.
    """
    directory = directory or _run_dir(None)
    events = _feedback_events(directory) + _snapshot_events(directory)
    extra = os.environ.get("HERMES_PARITY_EXTRA_DIRS")
    if extra:
        for extra_dir in (Path(p).expanduser() for p in extra.split(os.pathsep) if p.strip()):
            if extra_dir.is_dir():
                events.extend(_feedback_events(extra_dir))
                events.extend(_snapshot_events(extra_dir))
    return events


__all__ = [
    "PHASE_UNKNOWN",
    "get_computational",
    "get_metrics",
    "get_strategic",
    "load_events",
]
