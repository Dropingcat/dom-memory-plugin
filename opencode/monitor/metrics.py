"""Native metrics extraction from existing data sources.

Every value here is derived from artifacts the plugin already writes:

* the DOM ledger (``.dom-memory/main/dom.sqlite3``),
* the hook journal (``.dom-memory/observability/hooks-*.jsonl``),
* prompt snapshots (``.dom-memory/observability/prompts/``).

Nothing is stored separately and nothing is written.  The module is read-only
and dependency-free apart from the standard library and (optionally) the
``mockup`` chain verifier.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SNAPSHOT_LIMIT = 300
HOOK_LIMIT = 5000
SESSION_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SNAPSHOT_RE = re.compile(r"^[A-Za-z0-9._-]+\.json$")
DOM_MARKER = "[DOM MEMORY INDEX]"
SKILL_OPEN = "<available_skills>"
SKILL_CLOSE = "</available_skills>"
CAP_RE = re.compile(r"\bCAP\s*:\s*(\S[^\r\n;]*)", re.IGNORECASE)
TAU_IDLE = "[τ-gate] idle"
TAU_EMIT = "[τ-gate] emit"
QUEUE_MARKER = "dom.skill-queue"
ERROR_MARKER = "⚠️ dom_"

_CACHE: dict[str, tuple[float, int, dict]] = {}


# ---------------------------------------------------------------------------
# loading helpers


def _observability(project_dir) -> Path:
    return Path(project_dir) / ".dom-memory" / "observability"


def _read_snapshot(path: Path) -> dict | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    key = str(path)
    cached = _CACHE.get(key)
    if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
        return cached[2]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    data["_snapshot_id"] = "%s/%s" % (path.parent.name, path.name)
    data["_mtime"] = stat.st_mtime
    _CACHE[key] = (stat.st_mtime, stat.st_size, data)
    return data


def load_snapshots(project_dir, limit: int = SNAPSHOT_LIMIT) -> list[dict]:
    """Load prompt snapshots, oldest first.  ``limit`` keeps the newest ones."""
    root = _observability(project_dir) / "prompts"
    if not root.is_dir():
        return []
    found: list[tuple[float, str, Path]] = []
    try:
        candidates = list(root.glob("*/*.json"))
    except OSError:
        return []
    for path in candidates:
        if not SESSION_RE.match(path.parent.name) or not SNAPSHOT_RE.match(path.name):
            continue
        try:
            found.append((path.stat().st_mtime, path.name, path))
        except OSError:
            continue
    found.sort(key=lambda item: (item[0], item[1]))
    out = []
    for _mtime, _name, path in found[-max(1, limit):]:
        snapshot = _read_snapshot(path)
        if snapshot is not None:
            out.append(snapshot)
    return out


def load_hooks(project_dir, limit: int = HOOK_LIMIT) -> list[dict]:
    """Read the hook journal newest-last, capped at ``limit`` events."""
    obs = _observability(project_dir)
    try:
        paths = sorted(obs.glob("hooks-*.jsonl"))
    except OSError:
        return []
    events: list[dict] = []
    for path in paths:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
    events.sort(key=lambda item: str(item.get("ts") or ""))
    return events[-max(1, limit):]


# ---------------------------------------------------------------------------
# snapshot parsing


def _snapshot_texts(snapshot: dict) -> list[str]:
    system = snapshot.get("system")
    if not isinstance(system, list):
        return []
    texts = []
    for block in system:
        if isinstance(block, dict):
            texts.append(str(block.get("text") or ""))
        elif isinstance(block, str):
            texts.append(block)
    return texts


def _full_text(snapshot: dict) -> str:
    return "\n".join(_snapshot_texts(snapshot))


def _skills_info(text: str) -> tuple[int, int]:
    """Return (skill_count, block_chars) for the host ``<available_skills>`` block."""
    start = text.find(SKILL_OPEN)
    if start < 0:
        return 0, 0
    end = text.find(SKILL_CLOSE, start)
    if end < 0:
        return 0, len(text) - start
    block = text[start:end + len(SKILL_CLOSE)]
    return block.count("<skill>") + block.count("<skill "), len(block)


def _dom_notes_text(snapshot: dict) -> str:
    dom = snapshot.get("dom")
    notes = (dom or {}).get("notes") if isinstance(dom, dict) else None
    if isinstance(notes, list):
        chunks = [str(note.get("text") or "") for note in notes if isinstance(note, dict)]
        if chunks:
            return "\n".join(chunks)
    return "\n".join(t for t in _snapshot_texts(snapshot) if t.lstrip().startswith(DOM_MARKER))


def _dom_chars(snapshot: dict) -> int:
    blocks = snapshot.get("system_blocks")
    if isinstance(blocks, list):
        chars = 0
        for block in blocks:
            if isinstance(block, dict) and str(block.get("origin") or "") == "dom":
                try:
                    chars += int(block.get("chars") or 0)
                except (TypeError, ValueError):
                    pass
        if chars:
            return chars
    return len(_dom_notes_text(snapshot))


def _latest(snapshots: list[dict]) -> dict | None:
    if not snapshots:
        return None
    return max(snapshots, key=lambda snap: (float(snap.get("_mtime") or 0), str(snap.get("ts") or "")))


def _snapshot_totals(snapshot: dict) -> tuple[int, int, int]:
    """Return (total_chars, dom_chars, skills_chars)."""
    texts = _snapshot_texts(snapshot)
    total = sum(len(text) for text in texts)
    return total, _dom_chars(snapshot), _skills_info("\n".join(texts))[1]


def _snapshot_date(snapshot: dict) -> str:
    ts = str(snapshot.get("ts") or "")
    if len(ts) >= 10 and ts[4] == "-" and ts[7] == "-":
        return ts[:10]
    mtime = snapshot.get("_mtime")
    try:
        return datetime.fromtimestamp(float(mtime), timezone.utc).date().isoformat()
    except (TypeError, ValueError, OSError):
        return "unknown"


# ---------------------------------------------------------------------------
# hook parsing


def _skill_queue(event: dict) -> dict | None:
    queue = event.get("skill_queue")
    return queue if isinstance(queue, dict) else None


def _tau_counts(events: list[dict]) -> tuple[int, int]:
    idle = emit = 0
    for event in events:
        queue = _skill_queue(event)
        if queue is None:
            continue
        status = str(queue.get("status") or event.get("status") or "").lower()
        try:
            idle_count = int(queue.get("idle") or 0)
        except (TypeError, ValueError):
            idle_count = 0
        if status == "idle" or idle_count > 0:
            idle += 1
        elif status == "injected":
            emit += 1
    return idle, emit


def _queue_counts(events: list[dict]) -> tuple[int, int]:
    """Return (matches, total) for the router queue.

    A match is an injected/idle routing result whose top skill is a real
    capability rather than the ``skill_search`` fallback.
    """
    matches = total = 0
    for event in events:
        queue = _skill_queue(event)
        if queue is None:
            continue
        total += 1
        status = str(queue.get("status") or event.get("status") or "").lower()
        skill_id = str(queue.get("skill_id") or "")
        if status in ("injected", "idle", "ok") and skill_id and skill_id != "skill_search":
            matches += 1
    return matches, total


def _queue_count(events: list[dict]) -> int:
    """Best-effort number of skills the router queued for the current step."""
    latest = None
    for event in events:
        if _skill_queue(event) is None:
            continue
        extracted = event.get("extracted")
        queued = 0
        if isinstance(extracted, dict):
            try:
                queued = int(extracted.get("queued") or 0)
            except (TypeError, ValueError):
                queued = 0
        latest = max(latest or 0, queued)
    return latest or 0


def _event_phase(event: dict) -> str:
    """Phase recorded for a sigma by the phase classifier, '' when absent."""
    candidates = [event.get("phase")]
    for key in ("extracted", "step"):
        nested = event.get(key)
        if isinstance(nested, dict):
            candidates.append(nested.get("phase"))
    for value in candidates:
        if isinstance(value, str) and value.strip():
            return value.strip().lower()
    return ""


def _phase_counts(events: list[dict]) -> tuple[int, int]:
    """Return (unknown, classified) over hook events carrying a phase.

    Until AQ600 is wired into the hook, no event carries ``phase``; the metric
    then reports 0.0 unknown over 0 classified, so the dashboard stays stable.
    """
    unknown = classified = 0
    for event in events or ():
        phase = _event_phase(event)
        if not phase:
            continue
        classified += 1
        if phase == "unknown":
            unknown += 1
    return unknown, classified


def _ratio(numerator, denominator) -> float | None:
    if not denominator:
        return None
    return round(float(numerator) / float(denominator), 4)


def _seconds(value) -> float | None:
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# public collectors


def get_operational(project_dir, directory=None) -> dict:
    """Claims, events, chain, plan revision and open items from the DOM ledger."""
    run = Path(directory) if directory else Path(project_dir) / ".dom-memory" / "main"
    db = run / "dom.sqlite3"
    result = {
        "claim_count": 0,
        "event_count": 0,
        "chain_status": "MISSING_DB",
        "user_version": None,
        "plan_revision": None,
        "plan_item_count": 0,
        "plan_open_items": 0,
    }
    if not db.is_file():
        return result
    try:
        con = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
    except sqlite3.Error:
        result["chain_status"] = "STORAGE_CORRUPT"
        return result
    try:
        for key, table in (("claim_count", "claims"), ("event_count", "events")):
            try:
                result[key] = int(con.execute("SELECT count(*) FROM %s" % table).fetchone()[0])
            except sqlite3.Error:
                result[key] = 0
        try:
            result["user_version"] = int(con.execute("PRAGMA user_version").fetchone()[0])
        except sqlite3.Error:
            pass
        try:
            row = con.execute(
                "SELECT source_revision FROM plan_projection_state ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            result["plan_revision"] = row[0] if row else None
        except sqlite3.Error:
            pass
        try:
            rows = con.execute("SELECT status FROM current_plan_tasks WHERE archived=0").fetchall()
            result["plan_item_count"] = len(rows)
            closed = {"done", "completed", "cancelled", "canceled", "archived", "dropped"}
            result["plan_open_items"] = sum(
                1 for row in rows if str(row[0] or "").strip().lower() not in closed
            )
        except sqlite3.Error:
            pass
        try:
            from mockup.admission import verify_chain

            result["chain_status"] = str(verify_chain(con).get("status") or "UNKNOWN")
        except ImportError:
            result["chain_status"] = "UNKNOWN"
        except sqlite3.Error:
            result["chain_status"] = "STORAGE_CORRUPT"
    finally:
        con.close()
    return result


def get_computational(project_dir, hooks, snapshots) -> dict:
    """Aggregates over hooks and snapshots: reduction, τ-gate, durations, CAP."""
    if snapshots is None:
        snapshots = load_snapshots(project_dir)
    if hooks is None:
        hooks = load_hooks(project_dir)
    latest = _latest(snapshots)
    total_chars = dom_chars = skills_chars = 0
    skills_count = 0
    notes_text = ""
    if latest is not None:
        texts = _snapshot_texts(latest)
        text = "\n".join(texts)
        total_chars = sum(len(item) for item in texts)
        dom_chars = _dom_chars(latest)
        skills_count, skills_chars = _skills_info(text)
        notes_text = _dom_notes_text(latest)

    baseline_chars = 0
    for snapshot in snapshots:
        candidate = _skills_info(_full_text(snapshot))[1]
        if candidate > baseline_chars:
            baseline_chars = candidate
    if baseline_chars > 0 and skills_chars > 0 and skills_chars <= baseline_chars:
        reduction = round((1.0 - skills_chars / baseline_chars) * 100.0, 2)
    else:
        reduction = 0.0

    durations = []
    for event in hooks or []:
        value = _seconds(event.get("duration_ms"))
        if value is not None:
            durations.append(value)
    avg_duration = round(sum(durations) / len(durations), 1) if durations else None

    idle, emit = _tau_counts(hooks or [])
    tau = _ratio(idle, idle + emit)

    matches, total_routes = _queue_counts(hooks or [])
    hit_rate = _ratio(matches, total_routes)

    phase_unknown, phase_classified = _phase_counts(hooks or [])
    phase_unknown_rate = _ratio(phase_unknown, phase_classified) if phase_classified else 0.0

    notes_snapshots = cap_snapshots = 0
    for snapshot in snapshots:
        notes = _dom_notes_text(snapshot)
        if not notes:
            continue
        notes_snapshots += 1
        if CAP_RE.search(notes):
            cap_snapshots += 1
    cap_coverage = _ratio(cap_snapshots, notes_snapshots)

    overhead = None
    if total_chars > 0:
        overhead = round(dom_chars / total_chars * 100.0, 2)

    text = _full_text(latest) if latest is not None else ""
    return {
        "avg_hook_duration_ms": avg_duration,
        "tau_gate_efficiency": tau,
        "skills_reduction_pct": reduction,
        "cap_coverage": cap_coverage,
        "injection_overhead_pct": overhead,
        "queue_hit_rate": hit_rate,
        "phase_unknown_rate": phase_unknown_rate,
        "phase_classified_count": phase_classified,
        "skills_in_prompt_chars": skills_chars,
        "skills_in_prompt_count": skills_count,
        "snapshot_total_chars": total_chars,
        "notes_present": bool(notes_text),
        "skill_queue_present": bool(QUEUE_MARKER in text or "use:" in text),
        "tau_gate_idle": bool(TAU_IDLE in text or idle > 0),
        "tau_gate_emit": bool(TAU_EMIT in text or emit > 0),
        "error_help_present": bool(ERROR_MARKER in text),
        "snapshot_count": len(snapshots),
        "hook_count": len(hooks or []),
    }


def _trend(points: list[tuple[str, float | None]]) -> dict:
    usable = [(day, value) for day, value in points if isinstance(value, (int, float))]
    if not usable:
        return {"first": None, "last": None, "delta": None, "direction": "flat", "points": []}
    first_day, first = usable[0]
    last_day, last = usable[-1]
    delta = round(float(last) - float(first), 4)
    if abs(delta) < 1e-9:
        direction = "flat"
    else:
        direction = "up" if delta > 0 else "down"
    return {
        "first": round(float(first), 4),
        "last": round(float(last), 4),
        "delta": delta,
        "direction": direction,
        "from": first_day,
        "to": last_day,
    }


def get_strategic(project_dir, history_limit: int = 30) -> dict:
    """Per-day trends for reduction, queue hit rate, τ-gate and CAP coverage."""
    snapshots = load_snapshots(project_dir)
    hooks = load_hooks(project_dir)
    baseline_chars = 0
    for snapshot in snapshots:
        candidate = _skills_info(_full_text(snapshot))[1]
        if candidate > baseline_chars:
            baseline_chars = candidate

    by_day: dict[str, dict[str, list]] = {}
    for snapshot in snapshots:
        day = _snapshot_date(snapshot)
        bucket = by_day.setdefault(day, {"snapshots": [], "hooks": []})
        bucket["snapshots"].append(snapshot)
    for event in hooks:
        ts = str(event.get("ts") or "")
        if len(ts) < 10:
            continue
        by_day.setdefault(ts[:10], {"snapshots": [], "hooks": []})["hooks"].append(event)

    days = sorted(by_day)[-max(1, history_limit):]
    rows = []
    for day in days:
        bucket = by_day[day]
        latest = _latest(bucket["snapshots"])
        skills_chars = 0
        notes = ""
        cap_present = False
        if latest is not None:
            skills_chars = _skills_info(_full_text(latest))[1]
            notes = _dom_notes_text(latest)
            cap_present = bool(CAP_RE.search(notes))
        if baseline_chars > 0 and skills_chars > 0:
            reduction = round((1.0 - skills_chars / baseline_chars) * 100.0, 2)
        else:
            reduction = None
        idle, emit = _tau_counts(bucket["hooks"])
        tau = _ratio(idle, idle + emit)
        matches, total_routes = _queue_counts(bucket["hooks"])
        hit_rate = _ratio(matches, total_routes)
        cap_coverage = (1.0 if cap_present else 0.0) if notes else None
        rows.append(
            {
                "date": day,
                "skills_reduction_pct": reduction,
                "queue_hit_rate": hit_rate,
                "tau_efficiency": tau,
                "cap_coverage": cap_coverage,
                "snapshots": len(bucket["snapshots"]),
                "hooks": len(bucket["hooks"]),
            }
        )

    return {
        "window_days": history_limit,
        "days": rows,
        "skills_reduction_trend": _trend([(row["date"], row["skills_reduction_pct"]) for row in rows]),
        "queue_hit_rate_trend": _trend([(row["date"], row["queue_hit_rate"]) for row in rows]),
        "tau_efficiency_trend": _trend([(row["date"], row["tau_efficiency"]) for row in rows]),
        "cap_coverage_trend": _trend([(row["date"], row["cap_coverage"]) for row in rows]),
    }


def get_i_invariants(snapshots, hooks=None) -> dict:
    """Check I1-I6 against the newest prompt snapshot (all values are booleans).

    I1 one purpose per DOM block, I2 no host duplication, I3 DOM chars < 5% of
    the prompt, I4 available skills <= queued skills + 2, I5 every DOM block is
    measurable, I6 fail-open: hook errors never break prompt assembly.
    """
    invariants = {
        "I1_single_purpose": True,
        "I2_no_duplication": True,
        "I3_under_5pct": True,
        "I4_no_extra_skills": True,
        "I5_has_metrics": True,
        "I6_fail_open": True,
    }
    if hooks is not None:
        for event in hooks:
            if str(event.get("status") or "").lower() == "error" or event.get("error"):
                invariants["I6_fail_open"] = False
                break
    latest = _latest(snapshots or [])
    if latest is None:
        return invariants

    texts = _snapshot_texts(latest)
    full = "\n".join(texts)
    total_chars = sum(len(text) for text in texts)
    dom_blocks = [text for text in texts if text.lstrip().startswith(DOM_MARKER)]
    dom_chars = _dom_chars(latest)
    dom_text = "\n".join(dom_blocks)

    if dom_blocks:
        markers = sum(dom_text.count(marker) for marker in (DOM_MARKER, QUEUE_MARKER))
        invariants["I1_single_purpose"] = len(dom_blocks) == 1 and markers <= 1
        invariants["I2_no_duplication"] = full.count(DOM_MARKER) == 1
    if total_chars > 0 and dom_chars:
        invariants["I3_under_5pct"] = (dom_chars / total_chars) < 0.05

    skills_count = _skills_info(full)[0]
    queue_count = _queue_count(hooks or [])
    invariants["I4_no_extra_skills"] = skills_count <= queue_count + 2

    counts = latest.get("counts")
    invariants["I5_has_metrics"] = bool(dom_blocks) and isinstance(counts, dict) and total_chars > 0
    if not dom_blocks:
        invariants["I5_has_metrics"] = True

    invariants["I6_fail_open"] = (
        invariants["I6_fail_open"]
        and all(isinstance(snapshot, dict) for snapshot in snapshots or [])
    )
    return {key: bool(value) for key, value in invariants.items()}
