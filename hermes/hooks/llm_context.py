"""Hermes pre_llm_call hook: inject DOM project-memory context on every turn.

The Python hook programs are the single source of truth: this module only
decides *when* to run them and how their answer reaches the model.

Per turn:

1. **Plan file discovery** — scan the host's plan directories for a markdown
   plan written in the last 15 minutes, dedup by content digest and by the
   consumption stamp (``<file>.dom.json``), then run ``plan_hook.py --now``
   with the plan text and the conversation that produced it.
2. **Duty cycle** — run ``plan_check_hook.py`` with the user prompt: it
   autostarts the memory, drains the inbox and prints the project brief.
3. **Gates** — ``run_gates`` applies the tau-gate, L7 and the permission
   manager, and appends the ``select_step`` skill block.
4. **Budget** — the final context is clipped to 24K chars (head + tail) so a
   runaway brief cannot inflate every prompt.

The hook never blocks the session: every failure returns an empty context and
logs the error to stderr.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Iterable

HERMES_ROOT = Path(__file__).resolve().parents[1]
HOOKS_DIR = HERMES_ROOT / "hooks"

PLAN_MAX_AGE_S = 15 * 60
DISCUSSION_MAX_CHARS = 24000
DISCUSSION_MAX_MESSAGES = 80
DEFAULT_BUDGET = 24000
_BUDGET_MARKER = "\n\n[... compressed: saved %d chars ...]\n\n"

# Per-session content digest of the last plan file this session consumed.
_PLAN_DIGESTS: dict[str, str] = {}

# 429 lever 2 (repo): per-session plan_check spawn debounce.
_PLAN_CHECK_LAST: dict[str, float] = {}
_PLAN_CHECK_STATS: dict[str, int] = {"run": 0, "skipped": 0}
_PLAN_CHECK_MIN_SECONDS_ENV = "HERMES_PLAN_CHECK_MIN_SECONDS"


def _plan_check_allowed(session_id: str) -> bool:
    """True when the per-session window elapsed (default 10s; env override 0=off).
    Retried 429 host turns collapse N spawned plan_check runs into 1."""
    import time as _t

    try:
        window = float(os.environ.get(_PLAN_CHECK_MIN_SECONDS_ENV, "10") or "0")
    except ValueError:
        window = 10.0
    if window <= 0:
        _PLAN_CHECK_STATS["run"] += 1
        return True
    key = session_id or ""
    now = _t.monotonic()
    last = _PLAN_CHECK_LAST.get(key)
    if last is None or now - last >= window:
        _PLAN_CHECK_LAST[key] = now
        _PLAN_CHECK_STATS["run"] += 1
        return True
    _PLAN_CHECK_STATS["skipped"] += 1
    return False


def plan_check_stats() -> dict[str, int]:
    """{"run": n, "skipped": n} probe surface."""
    return dict(_PLAN_CHECK_STATS)


# ---------------------------------------------------------------------------
# subprocess plumbing
# ---------------------------------------------------------------------------

def _python() -> str:
    return os.environ.get("DOM_PYTHON") or os.environ.get("PYTHON_BIN") or sys.executable


def _run(
    script: Path,
    args: list[str],
    input_text: str = "",
    timeout: float = 60,
    directory: Path | None = None,
    session_id: str = "",
) -> tuple[str, str]:
    """Run a hook script; return ``(stdout, stderr)``, both stripped."""
    env = {
        **os.environ,
        "PYTHONPATH": str(HERMES_ROOT.parent),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    if directory is not None:
        env["DOM_DIRECTORY"] = str(directory)
        env["DOM_RUNTIME_ROOT"] = str(Path(directory).parent)
    if session_id:
        env["DOM_SESSION"] = session_id
        env["DOM_SESSION_SOURCE"] = "hook"
        env["DOM_ORIGIN"] = "hook"
    try:
        result = subprocess.run(
            [_python(), "-B", str(script)] + args,
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            cwd=str(HERMES_ROOT.parent),
            env=env,
        )
        return (result.stdout or "").strip(), (result.stderr or "").strip()
    except subprocess.TimeoutExpired:
        print("[llm_context] %s timed out after %ss" % (script.name, timeout), file=sys.stderr)
        return "", "timeout"
    except Exception as exc:
        print("[llm_context] %s failed: %s" % (script.name, exc), file=sys.stderr)
        return "", str(exc)


def _note_of(stdout: str) -> str:
    """A hook's model-facing note: JSON additionalContext or the plain text."""
    if not stdout:
        return ""
    try:
        data = json.loads(stdout)
    except (ValueError, TypeError):
        return stdout.strip()
    if isinstance(data, dict):
        hook = data.get("hookSpecificOutput")
        if isinstance(hook, dict):
            note = hook.get("additionalContext")
            if isinstance(note, str) and note.strip():
                return note.strip()
        for key in ("context", "additionalContext", "note"):
            note = data.get(key)
            if isinstance(note, str) and note.strip():
                return note.strip()
    return ""


# ---------------------------------------------------------------------------
# paths
# ---------------------------------------------------------------------------

def _project_directory() -> Path:
    raw = (
        os.environ.get("HERMES_PROJECT_DIR")
        or os.environ.get("OPENCODE_PROJECT_DIR")
        or os.getcwd()
    )
    return Path(raw).expanduser()


def _dom_directory(explicit: str | os.PathLike[str] | None = None) -> Path:
    if explicit:
        return Path(explicit).expanduser()
    raw = os.environ.get("DOM_DIRECTORY")
    if raw and raw.strip():
        return Path(raw).expanduser()
    return _project_directory() / ".dom-memory" / "main"


def _plan_dirs(project_dir: Path, explicit: str | os.PathLike[str] | None = None) -> list[Path]:
    """Plan directories in scan order, deduplicated; only existing dirs."""
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    for name in ("DOM_PLAN_DIR", "HERMES_PLAN_DIR"):
        raw = os.environ.get(name)
        if raw and raw.strip():
            candidates.append(Path(raw).expanduser())
    candidates.extend(
        [
            project_dir / ".hermes" / "plans",
            project_dir / ".opencode" / "plan",
            project_dir / ".claude" / "plans",
            Path.home() / ".hermes" / "plans",
            Path.home() / ".opencode" / "plan",
            Path.home() / ".claude" / "plans",
        ]
    )
    seen: set[str] = set()
    dirs: list[Path] = []
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.is_dir():
            dirs.append(path)
    return dirs


def newest_plan_file(
    plan_dirs: Iterable[Path],
    now: float | None = None,
    max_age_s: float = PLAN_MAX_AGE_S,
) -> Path | None:
    """Newest ``*.md`` in the plan directories, no older than ``max_age_s``."""
    import time

    current = time.time() if now is None else now
    best: tuple[float, Path] | None = None
    for directory in plan_dirs:
        try:
            names = list(Path(directory).iterdir())
        except OSError:
            continue
        for path in names:
            if path.suffix.lower() != ".md":
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if not path.is_file() or current - stat.st_mtime > max_age_s:
                continue
            if best is None or stat.st_mtime > best[0]:
                best = (stat.st_mtime, path)
    return best[1] if best else None


def stamp_path(plan_file: str | os.PathLike[str]) -> Path:
    """Mirror ``hooks/plan_hook.py``: the sidecar is ``<file>.dom.json``."""
    path = Path(plan_file)
    return path.with_name(path.name + ".dom.json")


def read_stamp(plan_file: str | os.PathLike[str]) -> dict[str, Any] | None:
    try:
        data = json.loads(stamp_path(plan_file).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _file_digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


# ---------------------------------------------------------------------------
# discussion extraction
# ---------------------------------------------------------------------------

def _message_text(message: Any) -> str:
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for part in content:
        if isinstance(part, dict) and part.get("type") == "text":
            text = part.get("text")
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
    return "\n".join(parts).strip()


def discussion_from_messages(messages: Any) -> str:
    """The tail of the conversation that produced the plan, role-marked.

    Keeps whole messages while they fit the budget and always keeps the newest
    one (truncated from the head), so the plan discussion survives a long
    session.  Mirrors ``discussionFromMessages`` in ``opencode/index.js``.
    """
    if not isinstance(messages, list):
        return ""
    lines: list[str] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        if role not in ("user", "assistant"):
            continue
        text = _message_text(message)
        if text:
            lines.append(("%s: %s" % ("User" if role == "user" else "Assistant", text)))

    kept: list[str] = []
    total = 0
    for line in reversed(lines[-DISCUSSION_MAX_MESSAGES:]):
        if not kept and len(line) > DISCUSSION_MAX_CHARS:
            kept.append(line[-DISCUSSION_MAX_CHARS:])  # the newest message is the plan itself
            break
        if kept and total + len(line) + 2 > DISCUSSION_MAX_CHARS:
            break
        kept.append(line)
        total += len(line) + 2
    return "\n\n".join(reversed(kept))


# ---------------------------------------------------------------------------
# plan discovery / ingestion
# ---------------------------------------------------------------------------

def _plan_payload(plan_text: str, session_id: str, discussion: str) -> str:
    return json.dumps(
        {
            "hook_event_name": "PostToolUse",
            "tool_name": "ExitPlanMode",
            "tool_input": {"plan": plan_text},
            "tool_response": {},
            "cwd": str(_project_directory()),
            "session_id": session_id or None,
            "dom_discussion": discussion or None,
        },
        ensure_ascii=False,
    )


def _discover_and_ingest(
    session_id: str,
    directory: Path,
    plan_dirs: list[Path],
    discussion: str,
    timeout: float,
) -> str:
    """Consume the newest unconsumed plan file; return a model-facing note."""
    plan_file = newest_plan_file(plan_dirs)
    if plan_file is None:
        return ""
    try:
        plan_text = plan_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    digest = hashlib.sha256(plan_text.encode("utf-8")).hexdigest()

    if _PLAN_DIGESTS.get(session_id or "") == digest:
        return ""  # this session already consumed this exact file

    stamp = read_stamp(plan_file)
    if stamp:
        stamp_session = stamp.get("session")
        if stamp_session and stamp_session != (session_id or ""):
            return ""  # consumed by another session; never steal it
        if stamp.get("digest") == digest and stamp_session == (session_id or ""):
            _PLAN_DIGESTS[session_id or ""] = digest
            return ""  # already consumed by this session in an earlier process

    plan_hook = HOOKS_DIR / "plan_hook.py"
    if not plan_hook.exists():
        return ""
    args = ["--now", "--directory", str(directory), "--plan-file", str(plan_file)]
    stdout, stderr = _run(
        plan_hook,
        args,
        _plan_payload(plan_text, session_id, discussion),
        timeout=timeout,
        directory=directory,
        session_id=session_id,
    )
    note = _note_of(stdout)
    if any(tag in stderr for tag in ("PLAN_INGESTED", "PLAN_UNCHANGED", "QUEUED")):
        _PLAN_DIGESTS[session_id or ""] = digest
    elif read_stamp(plan_file) is not None:
        _PLAN_DIGESTS[session_id or ""] = digest
    if stderr and not note:
        print("[llm_context] plan_hook: %s" % stderr[:300], file=sys.stderr)
    return note


# ---------------------------------------------------------------------------
# budget
# ---------------------------------------------------------------------------

def _budget() -> int:
    try:
        value = int(os.environ.get("DOM_CONTEXT_BUDGET") or DEFAULT_BUDGET)
    except ValueError:
        value = DEFAULT_BUDGET
    return max(1000, value)


def _fit_budget(text: str, budget: int | None = None) -> str:
    """Clip to the budget, keeping the head (brief header) and the tail (queue)."""
    limit = _budget() if budget is None else max(1, int(budget))
    if len(text) <= limit:
        return text
    marker = _BUDGET_MARKER % (len(text) - limit)
    head_len = max(1, limit * 2 // 5)
    tail_len = max(1, limit - head_len - len(marker))
    return text[:head_len] + marker + text[-tail_len:]


# ---------------------------------------------------------------------------
# context builder
# ---------------------------------------------------------------------------

def _status_fallback(directory: Path) -> str:
    """A compact DOM status header when no hook produced a brief."""
    db = directory / "dom.sqlite3"
    if not db.is_file():
        return ""
    try:
        import sqlite3

        conn = sqlite3.connect("file:%s?mode=ro" % db.as_posix(), uri=True, timeout=2)
        try:
            rev = conn.execute("SELECT source_revision FROM plan_projection_state LIMIT 1").fetchone()
            claims = conn.execute("SELECT COUNT(*) FROM claims").fetchone()
        finally:
            conn.close()
        revision = rev[0] if rev and rev[0] else "?"
        count = claims[0] if claims else 0
        return "[DOM plan %s, %d claims]" % (revision, count)
    except Exception:
        return ""


def build_context(
    user_message: str = "",
    session_id: str = "",
    is_first_turn: bool = False,
    conversation_history: Any = None,
    messages: Any = None,
    agent: str = "",
    directory: str | os.PathLike[str] | None = None,
    plan_dir: str | os.PathLike[str] | None = None,
    apply_gates: bool = True,
    budget: int | None = None,
) -> dict[str, Any]:
    """Build the DOM context block for one Hermes turn.

    Returns a dict with ``dom_context`` (the text to inject), ``raw_context``
    (before gates), ``gate_result``, ``blocked`` and ``warnings``.
    """
    parts: list[str] = []
    run_dir = _dom_directory(directory)
    project_dir = _project_directory()
    plan_dirs = _plan_dirs(project_dir, plan_dir)

    # 1. Plan file discovery first, so the duty-cycle brief below is fresh.
    if (agent or "").strip().lower() != "plan" and plan_dirs:
        try:
            discussion = discussion_from_messages(
                conversation_history if conversation_history is not None else messages
            )
            note = _discover_and_ingest(
                session_id=session_id,
                directory=run_dir,
                plan_dirs=plan_dirs,
                discussion=discussion,
                timeout=float(os.environ.get("DOM_PLAN_HOOK_TIMEOUT") or 30),
            )
            if note:
                parts.append(note)
        except Exception as exc:
            print("[llm_context] plan discovery: %s" % exc, file=sys.stderr)

    # 2. Duty cycle: autostart, inbox drain, brief.
    plan_check = HOOKS_DIR / "plan_check_hook.py"
    if plan_check.exists() and not _plan_check_allowed(session_id):
        pass  # 429 lever 2: spawn skipped inside the window (stats counted by _plan_check_allowed)
    if plan_check.exists():
        try:
            stdout, stderr = _run(
                plan_check,
                [str(run_dir)],
                user_message or "",
                timeout=float(os.environ.get("DOM_PLAN_CHECK_TIMEOUT") or 15),
                directory=run_dir,
                session_id=session_id,
            )
            note = _note_of(stdout)
            if note:
                parts.append(note)
            elif stdout.strip():
                parts.append(stdout.strip())
            if stderr:
                print("[llm_context] plan_check_hook: %s" % stderr[:300], file=sys.stderr)
        except Exception as exc:
            print("[llm_context] plan_check_hook: %s" % exc, file=sys.stderr)

    # 3. Last resort: a compact status header (never an empty memory view).
    if not parts:
        fallback = _status_fallback(run_dir)
        if fallback:
            parts.append(fallback)

    raw_context = "\n\n".join(part for part in parts if part)
    gate_result: dict[str, Any] = {}
    warnings: list[str] = []
    final = raw_context

    # 4. Gates: tau / L7 / permission / skill queue.
    if apply_gates:
        try:
            from .gate_router import run_gates

            gate_result = run_gates(
                user_message=user_message,
                dom_context=raw_context,
                session_id=session_id,
                is_first_turn=is_first_turn,
            )
            final = str(gate_result.get("inject") or "")
            warnings = list(gate_result.get("warnings") or [])
            if warnings:
                rendered = ["[dom-gate] " + warning for warning in warnings]
                final = "\n\n".join([part for part in [final] + rendered if part])
        except Exception as exc:
            print("[llm_context] run_gates: %s" % exc, file=sys.stderr)
            final = raw_context

    final = _fit_budget(final, budget)
    return {
        "dom_context": final,
        "raw_context": raw_context,
        "gate_result": gate_result,
        "blocked": bool(gate_result.get("blocked")),
        "warnings": warnings,
    }


__all__ = [
    "build_context",
    "discussion_from_messages",
    "newest_plan_file",
    "read_stamp",
    "stamp_path",
]
