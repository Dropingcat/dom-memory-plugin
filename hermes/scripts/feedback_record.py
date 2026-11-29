"""Hermes port of feedback_record.py — feedback bridge for skill load.

Fail-open contract: any failure prints a single {"status":"ERROR",...} object
on stdout and exits 0.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_HERMES_HOOKS = Path(__file__).resolve().parents[1]
if str(_HERMES_HOOKS) not in sys.path:
    sys.path.insert(0, str(_HERMES_HOOKS))


def emit(payload: dict) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":"), default=str))


def _via_queue(value):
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
    from hermes.engine.feedback import FeedbackStore

    directory = Path(args.directory).resolve() if args.directory else None
    store = FeedbackStore.for_session(args.session, directory)

    if args.op == "load":
        record = store.record_load(args.skill, via_queue=_via_queue(args.via_queue))
        return {"status": "OK", "op": "load", "skill_id": record.skill_id,
                "via_queue": record.via_queue, "turn": record.turn}
    if args.op == "injection":
        queued = json.loads(args.queue or "[]")
        if not isinstance(queued, list):
            return {"status": "ERROR", "error": "queue must be a JSON array"}
        record = store.record_injection(
            [str(skill) for skill in queued], args.step or "", args.fingerprint or "")
        return {"status": "OK", "op": "injection", "step_id": record.step_id,
                "queued": len(record.queued_skills), "turn": record.turn}
    if args.op == "labels":
        labels = [label.to_dict() for label in store.compute_labels()]
        return {"status": "OK", "op": "labels", "labels": labels}
    if args.op == "delta":
        return {"status": "OK", "op": "delta", "delta": store.weight_delta()}
    return {"status": "ERROR", "error": "unknown op: %s" % (args.op,)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Hermes DOM skill feedback bridge")
    parser.add_argument("--op", default="load", choices=("load", "injection", "labels", "delta"))
    parser.add_argument("--session", required=True, help="session id")
    parser.add_argument("--skill", default=None, help="loaded skill id (op=load)")
    parser.add_argument("--step", default=None, help="step id (op=injection)")
    parser.add_argument("--fingerprint", default=None, help="block fingerprint (op=injection)")
    parser.add_argument("--queue", default=None, help="JSON array of skill ids (op=injection)")
    parser.add_argument("--via-queue", default="auto", help="auto | 1 | 0")
    parser.add_argument("--directory", default=None, help="DOM run directory")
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
    except Exception as exc:
        emit({"status": "ERROR", "error": "%s: %s" % (type(exc).__name__, str(exc)[:200])})
    return 0


if __name__ == "__main__":
    sys.exit(main())