"""Check the native metrics endpoint: /api/metrics and its four sections.

Builds a throwaway project with a real DOM ledger (one claim), two prompt
snapshots (skills 20 -> 2) and a hook journal, then asserts the endpoint
derives operational, computational, strategic and invariant metrics.

Run: python -B tests/check_metrics.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "opencode"))

from mockup.admission import Service  # noqa: E402
from monitor.server import serve  # noqa: E402

INVARIANT_KEYS = {
    "I1_single_purpose",
    "I2_no_duplication",
    "I3_under_5pct",
    "I4_no_extra_skills",
    "I5_has_metrics",
    "I6_fail_open",
}


def get_json(url: str, token: str, path: str):
    request = Request(url + path, headers={"Authorization": "Bearer " + token})
    with urlopen(request, timeout=15) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def skills_block(count: int, description: int = 90) -> str:
    entries = []
    for index in range(count):
        entries.append(
            "  <skill>\n"
            "    <id>skill-%d</id>\n"
            "    <name>skill-%d</name>\n"
            "    <description>%s</description>\n"
            "  </skill>" % (index, index, "x" * description)
        )
    return "<available_skills>\n" + "\n".join(entries) + "\n</available_skills>"


def dom_notes(open_items: int) -> str:
    return (
        "[DOM MEMORY INDEX] plan r7 · %d items / %d open · 3 claims · CHAIN_OK\r\n"
        'CURRENT: П2 "metrics" [pending] anchor abcdef12 CAP: sqlite,migration\r\n'
        "NEXT: 1) finish metrics [pending]"
    ) % (open_items, open_items)


def snapshot_doc(ts: str, skill_count: int, dom_text: str) -> dict:
    core = "You are an AI agent running in OpenCode. " + ("core guidance " * 600)
    blocks = [
        ("core/system", core),
        ("core/codemode,core/skill-guidance", skills_block(skill_count)),
        ("dom", dom_text),
    ]
    system = [{"type": "text", "text": text} for _origin, text in blocks]
    return {
        "schema": "dom.prompt-snapshot/2",
        "ts": ts,
        "session_id": "s1",
        "system": system,
        "counts": {
            "system_blocks": len(system),
            "chars": sum(len(text) for _origin, text in blocks),
        },
        "system_blocks": [
            {"index": index, "origin": origin, "chars": len(text)}
            for index, (origin, text) in enumerate(blocks)
        ],
    }


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        project = Path(tmp)
        run_dir = project / ".dom-memory" / "main"
        run_dir.mkdir(parents=True, exist_ok=True)
        previous = os.environ.get("DOM_RUNTIME_ROOT")
        os.environ["DOM_RUNTIME_ROOT"] = str(project / ".dom-memory")
        try:
            svc = Service(run_dir, profile="lite", review_mode="auto")
            svc.start(request="metrics endpoint test")
            svc.claim("main", "text", "metrics claim")
        finally:
            if previous is None:
                os.environ.pop("DOM_RUNTIME_ROOT", None)
            else:
                os.environ["DOM_RUNTIME_ROOT"] = previous

        obs = project / ".dom-memory" / "observability"
        obs.mkdir(parents=True, exist_ok=True)
        hooks = [
            {
                "ts": "2026-11-27T10:00:00Z",
                "hook": "context",
                "status": "injected",
                "session_id": "s1",
                "duration_ms": 120,
                "extracted": {"queued": 1},
                "skill_queue": {"status": "injected", "skill_id": "sqlite-migration", "idle": 0},
            },
            {
                "ts": "2026-11-27T10:01:00Z",
                "hook": "context",
                "status": "ok",
                "session_id": "s1",
                "duration_ms": 80,
                "extracted": {"queued": 1},
                "skill_queue": {"status": "idle", "skill_id": "sqlite-migration", "idle": 2},
            },
        ]
        (obs / "hooks-2026-11-27-1234.jsonl").write_text(
            "\n".join(json.dumps(event) for event in hooks) + "\n", encoding="utf-8"
        )

        now = datetime.now(timezone.utc)
        older = now - timedelta(days=1)
        snap_dir = obs / "prompts" / "s1"
        snap_dir.mkdir(parents=True, exist_ok=True)
        old_path = snap_dir / "old.json"
        new_path = snap_dir / "new.json"
        old_path.write_text(
            json.dumps(snapshot_doc(older.isoformat(), 20, dom_notes(40))), encoding="utf-8"
        )
        new_path.write_text(
            json.dumps(snapshot_doc(now.isoformat(), 2, dom_notes(3))), encoding="utf-8"
        )
        old_stamp = time.time() - 86400
        new_stamp = time.time()
        os.utime(old_path, (old_stamp, old_stamp))
        os.utime(new_path, (new_stamp, new_stamp))

        monitor = serve(project, port=0, token="t")
        try:
            status, data = get_json(monitor.url, "t", "/api/metrics")
            assert status == 200, status

            for section in ("operational", "computational", "strategic", "i_invariants", "updated_at"):
                assert section in data, (section, data.keys())

            ops = data["operational"]
            assert ops["claim_count"] > 0, ops
            assert ops["event_count"] > 0, ops
            assert ops["chain_status"] == "CHAIN_OK", ops
            assert isinstance(ops["user_version"], int) and ops["user_version"] >= 1, ops
            assert "plan_revision" in ops and "plan_open_items" in ops, ops

            comp = data["computational"]
            assert comp["skills_reduction_pct"] > 0, comp
            assert isinstance(comp["tau_gate_efficiency"], float), comp
            assert comp["tau_gate_efficiency"] == 0.5, comp
            assert comp["avg_hook_duration_ms"] == 100.0, comp
            assert comp["injection_overhead_pct"] < 5, comp
            assert comp["cap_coverage"] == 1.0, comp
            assert comp["snapshot_count"] == 2, comp

            inv = data["i_invariants"]
            assert INVARIANT_KEYS <= set(inv), inv
            assert inv, inv
            for key, value in inv.items():
                assert isinstance(value, bool), (key, value)
            assert all(inv.values()), inv

            strat = data["strategic"]
            assert strat["days"], strat
            for key in (
                "skills_reduction_trend",
                "queue_hit_rate_trend",
                "tau_efficiency_trend",
                "cap_coverage_trend",
            ):
                assert key in strat, (key, strat.keys())
            assert data["updated_at"]

            # The endpoint stays behind the same bearer-token gate as the rest.
            try:
                urlopen(monitor.url + "/api/metrics", timeout=5)
                raise AssertionError("expected 401")
            except HTTPError as exc:
                assert exc.code == 401, exc
        finally:
            monitor.close()

    print("PASS check_metrics: operational, computational, strategic, I1-I6, auth")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
