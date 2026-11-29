"""Hermes pre_llm_call hook: inject DOM project-memory context on every turn.

Replaces index.js from OpenCode: runs plan_check_hook.py for duty cycle,
plan_hook.py on first turn, and injects plan/claims context into the model.
The Python hook programs are the single source of truth; this file only
decides when to run them and how their answer reaches the model.

Usage from a Hermes plugin's pre_llm_call::

    from hermes.hooks.llm_context import build_context
    context = build_context(user_message="...", session_id="...", is_first_turn=True)
    # context text -> return dict or inject via pre_llm_call

The hook never blocks the session: every failure returns an empty context
and logs the error to stderr.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERMES_ROOT = Path(__file__).resolve().parents[1]
HOOKS_DIR = HERMES_ROOT / "hooks"
HELP_GATE_ENABLED = os.environ.get("DOM_HELP_GATE", "0") == "1"


def _python():
    return os.environ.get("DOM_PYTHON") or os.environ.get("PYTHON_BIN") or sys.executable


def _run(script, args, input_text="", timeout=60, directory=None):
    """Run a hook script and return its stdout."""
    try:
        env = {**os.environ, "PYTHONPATH": str(HERMES_ROOT.parent)}
        if directory:
            env["DOM_DIRECTORY"] = str(directory)
            env["DOM_RUNTIME_ROOT"] = str(Path(directory).parent)
        result = subprocess.run(
            [_python(), "-B", str(script)] + args,
            input=input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(HERMES_ROOT.parent),
            env=env,
        )
        return result.stdout.strip()
    except subprocess.TimeoutExpired:
        print(f"[llm_context] {script.name} timed out after {timeout}s", file=sys.stderr)
        return ""
    except Exception as e:
        print(f"[llm_context] {script.name} failed: {e}", file=sys.stderr)
        return ""


def help_for(tool_name, help_data):
    """Get help text for a DOM tool."""
    return help_data.get(tool_name, help_data.get("_default", ""))


def build_context(user_message="", session_id="", is_first_turn=False):
    """Build DOM context block for a Hermes turn.

    Returns a dict with:
        dom_context (str): text to inject into the model prompt, or empty if nothing relevant
    """
    context_parts = []

    # 1. Duty cycle: run plan_check_hook on every turn
    plan_check = HOOKS_DIR / "plan_check_hook.py"
    directory = os.environ.get("DOM_DIRECTORY", "")
    if plan_check.exists():
        output = _run(plan_check, [directory] if directory else [], user_message or "", directory=directory or None)
        if output:
            try:
                data = json.loads(output)
                note = data.get("hookSpecificOutput", {}).get("additionalContext", "")
                if note:
                    context_parts.append(note)
            except (ValueError, TypeError):
                if output.strip():
                    context_parts.append(output.strip())
    
    # Always add a brief DOM status header if nothing else was injected
    if not context_parts and directory:
        try:
            import sqlite3
            db = Path(directory) / "dom.sqlite3"
            if db.exists():
                conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
                rev = conn.execute("SELECT source_revision FROM plan_projection_state").fetchone()
                claims = conn.execute("SELECT COUNT(*) FROM claims").fetchone()
                conn.close()
                status = f"[DOM plan {rev[0] if rev else '?'}, {claims[0]} claims]"
                context_parts.append(status)
        except Exception:
            pass

    # 2. First turn: run plan_hook to ingest any pending plan
    if is_first_turn:
        plan_hook = HOOKS_DIR / "plan_hook.py"
        if plan_hook.exists():
            output = _run(plan_hook, ["--now"], "", timeout=30)
            if output:
                try:
                    data = json.loads(output)
                    note = data.get("hookSpecificOutput", {}).get("additionalContext", "")
                    if note:
                        context_parts.append(note)
                except (ValueError, TypeError):
                    if output:
                        context_parts.append(output)

    # 3. Build the context block
    if context_parts:
        combined = "\n\n".join(context_parts)
        return {"dom_context": combined}

    return {"dom_context": ""}