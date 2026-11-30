"""Hermes plugin entry point for the DOM memory hook.

Hermes calls ``register(ctx)`` once per plugin load.  The callback registered
for ``pre_llm_call`` runs before every model request and returns
``{"context": "..."}`` (injected into the user message) or ``None``.

The DOM run directory is resolved in this order:

1. ``DOM_DIRECTORY`` environment variable (explicit host configuration);
2. ``dom-branches.json`` in the Hermes home (the desktop pane's config);
3. ``<project>/.dom-memory/main`` (the same default the hook programs use).

The work is synchronous (subprocess hooks + SQLite reads); the callback is
``async`` only because Hermes resolves coroutine callbacks.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def _hermes_home() -> Path:
    try:
        from hermes_constants import get_hermes_home  # type: ignore

        return Path(get_hermes_home())
    except Exception:
        return Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))


def _project_directory() -> Path:
    raw = (
        os.environ.get("HERMES_PROJECT_DIR")
        or os.environ.get("OPENCODE_PROJECT_DIR")
        or os.getcwd()
    )
    return Path(raw).expanduser()


def _dom_directory() -> Path:
    raw = os.environ.get("DOM_DIRECTORY")
    if raw and raw.strip():
        return Path(raw).expanduser()

    config = _hermes_home() / "dom-branches.json"
    try:
        data = json.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if isinstance(data, dict):
        directory = data.get("directory")
        if isinstance(directory, str) and directory.strip():
            return Path(directory).expanduser()

    return _project_directory() / ".dom-memory" / "main"


async def inject_dom_context(user_message: str = "", **kwargs):
    """``pre_llm_call`` callback: build the DOM context and return it."""
    try:
        directory = _dom_directory()
        if directory is not None:
            os.environ["DOM_DIRECTORY"] = str(directory)
            os.environ.setdefault("DOM_RUNTIME_ROOT", str(directory.parent))

        from .hooks.llm_context import build_context

        ctx = build_context(
            user_message=user_message,
            session_id=str(kwargs.get("session_id") or ""),
            is_first_turn=bool(kwargs.get("is_first_turn", False)),
            conversation_history=kwargs.get("conversation_history") or kwargs.get("messages"),
            agent=str(kwargs.get("agent") or ""),
            directory=directory,
        )
        if ctx.get("blocked"):
            warnings = ctx.get("warnings") or []
            message = warnings[0] if warnings else "dom: L7 gate blocked"
            return {"action": "block", "message": message}
        text = str(ctx.get("dom_context") or "")
        if text.strip():
            return {"context": text}
    except Exception as exc:  # a broken plugin must not break the host turn
        print("[dom-memory] pre_llm_call failed: %s" % exc, file=sys.stderr)
    return None


def register(ctx) -> None:
    """Register the plugin's hooks with the Hermes plugin context."""
    ctx.register_hook("pre_llm_call", inject_dom_context)
    return None


__all__ = ["inject_dom_context", "register"]
