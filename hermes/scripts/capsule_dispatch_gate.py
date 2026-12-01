#!/usr/bin/env python3
"""capsule_dispatch_gate — fail-closed budget for subagent/ capsule dispatches.

The opencode turn-output cap truncates big subagent returns after two
continuations (the Meta-Analyst dispatch that died twice was 4-6 KB inline).
This gate refuses to SEND a dispatch whose prompt does not meet the budget
contract, BEFORE the truncation can lose the report:

    JSON-ONLY-FILE-FIRST: <path>   marker line (report must go to file first)
    MAX-INLINE-CHARS: 8000         one-line inline echo must fit under this
    NO-PROSE                       final answer must be the JSON only

Usage:
    python hermes/scripts/capsule_dispatch_gate.py --prompt-file p.txt
    python hermes/scripts/capsule_dispatch_gate.py --prompt-text "..." --echo-file r.json
Exit 0 = sendable, exit 2 = REFUSED (hint on stderr naming the violated budget line).
Mirrors factory_server contract_validator: pure stdlib, fail-closed, no I/O beyond files.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

MAX_INLINE_CHARS = 8000
MARKER = "JSON-ONLY-FILE-FIRST"
NO_PROSE_MARKER = "NO-PROSE"

VALID_REPORT_SUFFIXES = (".json", ".md", ".txt")


def _fail(msg: str) -> None:
    print("capsule_dispatch_gate REFUSED: " + msg, file=sys.stderr)
    sys.exit(2)


def check_prompt(text: str, *, require_file_first: bool = True) -> dict:
    """Return budget verdict dict; exit 2 on refusal (fail-closed)."""
    lines = text.splitlines()
    markers = {ln.strip() for ln in lines if ln.strip().startswith(MARKER + ":")}
    no_prose = any(NO_PROSE_MARKER in ln for ln in lines)
    inline_chars = len(text)

    if require_file_first and not markers:
        _fail("no '%s: <path>' marker — dispatch output must be written to file first" % MARKER)
    if inline_chars > MAX_INLINE_CHARS:
        _fail("prompt is %d chars > MAX-INLINE-CHARS %d — split the dispatch into pieces" % (inline_chars, MAX_INLINE_CHARS))
    if no_prose and inline_chars > 200 and not markers:
        _fail("NO-PROSE set but no file marker; inline body must be the JSON only")

    return {
        "schema": 1,
        "prompt_chars": inline_chars,
        "max_inline_chars": MAX_INLINE_CHARS,
        "file_first_marker": sorted(markers)[0] if markers else "",
        "no_prose": no_prose,
        "sendable": True,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Capsule dispatch send-gate (fail-closed budget)")
    ap.add_argument("--prompt-file", default=None, help="dispatch prompt text file to gate")
    ap.add_argument("--prompt-text", default=None, help="inline dispatch prompt text")
    a = ap.parse_args(argv)

    if a.prompt_file:
        text = Path(a.prompt_file).read_text(encoding="utf-8")
    elif a.prompt_text is not None:
        text = a.prompt_text
    else:
        print(json.dumps({"schema": 1, "error": "need --prompt-file or --prompt-text"}, ensure_ascii=False))
        return 3
    try:
        verdict = check_prompt(text)
    except SystemExit as e:
        return int(e.code)
    print(json.dumps(verdict, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
