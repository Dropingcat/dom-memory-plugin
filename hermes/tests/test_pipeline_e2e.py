"""E2E integration test — the full Hermes pre_llm_call chain.

One turn runs the gates, the skill queue, feedback and observability; a
second turn with the same brief is deduped by the tau-gate.

Run with: cd <project_root> && python -m pytest hermes/tests/test_pipeline_e2e.py -v
"""
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

from hermes.hooks.gate_router import (
    permission_clear,
    run_gates,
    tau_clear_all,
)
from hermes.hooks.feedback_record import clear as fb_clear
from hermes.hooks.feedback_record import query as fb_query
from hermes.hooks.feedback_record import stats as fb_stats
from hermes.hooks.observability import capture_snapshot
from hermes.hooks.observability import query as obs_query
from hermes.hooks.observability import stats as obs_stats

BRIEF = (
    '[DOM MEMORY INDEX] plan r63\n'
    '  CURRENT: AG200 "Gate pipeline" [AG200] [pending]  '
    '\u2234 root/AG200/5ce17abb CAP: migration  \u2192 sqlite migration\n'
    '  CURRENT MEANING: migrate the ledger schema to the branch version\n'
)


def setup_function():
    """Reset gate state before each test."""
    tau_clear_all()
    permission_clear()


def test_full_turn_chain():
    """One turn: gates run, queue built, feedback logged, snapshot captured."""
    fb_clear()
    result = run_gates(
        user_message="\u043f\u043e\u043a\u0430\u0437\u0430\u0442\u044c \u0441\u0442\u0430\u0442\u0443\u0441 \u043f\u043b\u0430\u043d\u0430",
        dom_context=BRIEF,
        session_id="test-session-e2e",
        is_first_turn=True,
    )

    # The DOM context and the selected skill are injected.
    assert result["inject"] != ""
    assert "[DOM MEMORY INDEX]" in result["inject"]
    assert "sqlite-migration" in result["inject"]

    # Gate stats are present.
    assert "tau_dedup" in result["gate_stats"]
    assert "l7_warn" in result["gate_stats"]
    assert result["queue"] == ["sqlite-migration"]

    # Feedback records the queue injection.
    records = fb_query(limit=10)
    assert any(record.get("action") == "inject" for record in records)

    # Observability wrote one snapshot for the session.
    snaps = obs_query(session_id="test-session-e2e", limit=20)
    assert len(snaps) >= 1
    assert any(snap["dom_context_len"] > 0 for snap in snaps)


def test_second_turn_dedups():
    """The same brief on the next turn is suppressed by the tau-gate."""
    fb_clear()
    r1 = run_gates(user_message="turn 1", dom_context=BRIEF, session_id="test-session-e2e-2")
    assert r1["inject"] != ""

    r2 = run_gates(user_message="turn 2", dom_context=BRIEF, session_id="test-session-e2e-2")
    assert r2["gate_stats"]["tau_dedup"] == 1
    assert "[DOM MEMORY INDEX]" not in r2["inject"]
    assert "sqlite-migration" not in r2["inject"]


def test_l7_never_blocks_write_turn():
    """L7 is advisory end-to-end: it records the advisory but never blocks the
    turn and never puts the warning string in the host list (4a29b45)."""
    result = run_gates(
        user_message="\u0437\u0430\u043f\u0438\u0448\u0438 claim \u043f\u0440\u043e \u0440\u0435\u0430\u043b\u0438\u0437\u0430\u0446\u0438\u044e",
        dom_context="",
        session_id="test-session-e2e-3",
    )
    assert result["gate_stats"].get("l7_warn") == 1, "advisory counter recorded"
    assert result["blocked"] is False, "session turn must proceed"
    assert result["warnings"] == [], "advisory string never reaches the host"


def test_feedback_stats():
    """Feedback stats aggregate correctly."""
    fb_clear()
    from hermes.hooks.feedback_record import record

    record("dom-memory", "load", session_id="stat-test")
    record("dom-memory", "invoke", session_id="stat-test")
    record("sqlite-migration", "load", session_id="stat-test")

    stats = fb_stats(session_id="stat-test")
    assert stats["total"] == 3
    assert stats["by_action"]["load"] == 2
    assert stats["by_action"]["invoke"] == 1
    assert any(item["skill"] == "dom-memory" for item in stats["top"])


def test_observability_snapshot_shape():
    """Snapshot has all expected fields."""
    snap = capture_snapshot(
        session_id="shape-test",
        turn_id="t1",
        user_message="hello world",
        dom_context="[DOM plan r63]",
        gate_warnings=["test warning"],
        gate_stats={"tau_dedup": 0, "l7_warn": 0},
        skill_queue=[{"skill": "dom-memory", "confidence": 0.5, "reason": "default"}],
        is_first_turn=False,
    )
    for field in (
        "ts",
        "session_id",
        "user_message_len",
        "dom_context_len",
        "gate_warnings",
        "gate_stats",
        "skill_queue",
    ):
        assert field in snap, f"missing field: {field}"
    assert snap["user_message_len"] == len("hello world")
    assert snap["skill_queue"][0]["skill"] == "dom-memory"


def test_observability_stats():
    """Observability stats aggregate over recorded snapshots."""
    capture_snapshot(
        session_id="obs-stats-test",
        turn_id="t1",
        user_message="a",
        dom_context="b",
        gate_stats={"tau_dedup": 2, "l7_warn": 1},
    )
    stats = obs_stats()
    assert stats["total_snapshots"] >= 1
