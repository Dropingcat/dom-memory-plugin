#!/usr/bin/env python3
"""Feedback bridge for the ``execute.after`` hook: one skill load, one line of JSON.

Called from ``opencode/index.js`` through ``spawnSync`` when a *skill* tool call
completes:

    python -B scripts/feedback_record.py --op load --session <id> --skill <skill-id>
        [--via-queue auto|1|0] [--directory <dom run dir>]

Other operations are for inspection and tests, never for routing: ``labels`` and
``delta`` only read the session sidecar.

Fail-open contract: any failure prints a single ``{"status":"ERROR",...}`` object on
stdout and exits 0.  The feedback layer is derived data; a broken sidecar must never
block a tool call or a model request.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# scripts/ -> opencode/, the package root that holds mockup/.
PLUGIN_ROOT = Path(__file__).resolve().parents[1]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))


def emit(payload: dict) -> None:
    """One UTF-8 JSON line on stdout, whatever the console locale is."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):  # pragma: no cover - exotic stdout
        pass
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str))


def _via_queue(value):
    """``auto`` -> None (derive from the latest injection); otherwise an explicit bool."""
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("", "auto", "none"):
        return None
    if text in ("1", "true", "yes", "y"):
        return True
    if text in ("0", "false", "no", "n"):
        return False
    return None


def run(args) -> dict:
    from mockup.feedback import FeedbackStore

    directory = Path(args.directory).resolve() if args.directory else None
    store = FeedbackStore.for_session(args.session, directory)

    if args.op == "load":
        record = store.record_load(args.skill, via_queue=_via_queue(args.via_queue))
        return {
            "status": "OK",
            "op": "load",
            "skill_id": record.skill_id,
            "via_queue": record.via_queue,
            "turn": record.turn,
        }

    if args.op == "injection":
        queued = json.loads(args.queue or "[]")
        if not isinstance(queued, list):
            return {"status": "ERROR", "error": "queue must be a JSON array"}
        record = store.record_injection(
            [str(skill) for skill in queued], args.step or "", args.fingerprint or "")
        return {
            "status": "OK",
            "op": "injection",
            "step_id": record.step_id,
            "queued": len(record.queued_skills),
            "turn": record.turn,
        }

    if args.op == "labels":
        labels = [label.to_dict() for label in store.compute_labels()]
        return {"status": "OK", "op": "labels", "labels": labels}

    if args.op == "delta":
        return {"status": "OK", "op": "delta", "delta": store.weight_delta()}

    return {"status": "ERROR", "error": "unknown op: %s" % (args.op,)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="DOM skill feedback bridge (one observation)")
    parser.add_argument("--op", default="load",
                        choices=("load", "injection", "labels", "delta"))
    parser.add_argument("--session", required=True, help="session id the observation belongs to")
    parser.add_argument("--skill", default=None, help="loaded skill id (op=load)")
    parser.add_argument("--step", default=None, help="step id (op=injection)")
    parser.add_argument("--fingerprint", default=None, help="block fingerprint (op=injection)")
    parser.add_argument("--queue", default=None, help="queued skill ids as a JSON array (op=injection)")
    parser.add_argument("--via-queue", default="auto",
                        help="auto (derive from the latest injection) | 1 | 0")
    parser.add_argument("--directory", default=None, help="DOM run directory (scopes the sidecar)")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        emit({"status": "ERROR", "error": "invalid arguments"})
        return 0

    if args.op == "load" and not str(args.skill or "").strip():
        emit({"status": "ERROR", "error": "op=load needs --skill"})
        return 0

    try:
        emit(run(args))
    except Exception as exc:  # the whole point: never raise into the host hook
        emit({"status": "ERROR", "error": "%s: %s" % (type(exc).__name__, str(exc)[:200])})
    return 0


if __name__ == "__main__":
    sys.exit(main())
