"""Tests for gate_router — tau-gate dedup, L7 write check, permission manager.

Run with: cd <project_root> && python -m pytest hermes/tests/test_gate_router.py -v
"""
import sqlite3
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

from hermes.hooks.gate_router import (
    l7_check,
    permission_allowed,
    permission_clear,
    run_gates,
    tau_clear_all,
    tau_clear_session,
    tau_peek,
)

BRIEF = (
    '[DOM MEMORY INDEX] plan r62\n'
    '  CURRENT: AG100 "Schema version per branch" [AG100] [pending]  '
    '\u2234 root/AG100/42788ea6 CAP: migration  \u2192 sqlite migration\n'
    '  CURRENT MEANING: migrate the ledger schema\n'
    '  NOW: add the branch schema version\n'
)

BARE_BRIEF = '[DOM plan r63, 113 claims]'


def setup_function():
    tau_clear_all()
    permission_clear()


def test_tau_dedup_blocks_repeat():
    """Same brief twice in one session: the second turn is deduped."""
    r1 = run_gates(user_message="status", dom_context=BRIEF, session_id="tau-1")
    assert r1["inject"] != ""
    assert r1["gate_stats"]["tau_dedup"] == 0

    r2 = run_gates(user_message="status again", dom_context=BRIEF, session_id="tau-1")
    assert r2["inject"] == "", "second injection should be suppressed"
    assert r2["gate_stats"]["tau_dedup"] == 1


def test_tau_clear_session_reemits():
    """Clearing one session lets the same brief through again."""
    run_gates(user_message="status", dom_context=BRIEF, session_id="tau-2")
    tau_clear_session("tau-2")
    r = run_gates(user_message="status", dom_context=BRIEF, session_id="tau-2")
    assert r["inject"] != ""


def test_tau_sessions_are_isolated():
    """A dedup hit in one session does not suppress another session."""
    run_gates(user_message="a", dom_context=BRIEF, session_id="tau-a")
    r = run_gates(user_message="b", dom_context=BRIEF, session_id="tau-b")
    assert r["inject"] != ""
    assert r["gate_stats"]["tau_dedup"] == 0


def test_tau_fingerprint_change_reemits():
    """A new plan revision changes the fingerprint and is injected."""
    r1 = run_gates(user_message="a", dom_context=BRIEF, session_id="tau-3")
    assert r1["inject"] != ""
    changed = BRIEF.replace("plan r62", "plan r63")
    r2 = run_gates(user_message="b", dom_context=changed, session_id="tau-3")
    assert r2["inject"] != "", "a new plan version must re-emit"
    assert tau_peek("tau-3") is not None


def test_l7_warns_on_write_keywords():
    """Write INTENT keeps the L7 advisory in gate stats/feedback only; it never
    lands in the host warnings list and never blocks a session turn (4a29b45)."""
    r = run_gates(user_message="call dom_claim with branch=AA", dom_context="")
    assert r["gate_stats"].get("l7_warn") == 1, "advisory recorded in stats"
    assert r["warnings"] == [], "advisory stays out of the host warnings list"
    assert r["blocked"] is False, "L7 never blocks a session turn"
    assert r["gate_stats"].get("l7_warn_silent") is None  # 'call ...' is intent


def test_l7_passes_on_read_only():
    """Read-only prompts produce no L7 warning."""
    r = run_gates(user_message="what is the plan status?", dom_context="")
    assert not any("L7" in warning for warning in r["warnings"])
    assert r["blocked"] is False


def test_l7_disabled():
    """l7_check(enabled=False) never warns."""
    assert l7_check("call dom_claim", enabled=False) is None


def test_l7_db_probe_read_claim_passes(tmp_path):
    """A read receipt for this session makes the probe authoritative: pass."""
    db = tmp_path / "dom.sqlite3"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE read_receipts (session_id TEXT, claim_id TEXT)")
    conn.execute("INSERT INTO read_receipts VALUES ('s1', 'read-claim')")
    conn.commit()
    conn.close()

    result = l7_check(
        "update claim read-claim",
        session_id="s1",
        claim_ids=["read-claim"],
        db_path=db,
    )
    assert result is None


def test_l7_db_probe_unread_claim_warns(tmp_path):
    """A missing receipt is a warning, even when the message has no keywords."""
    db = tmp_path / "dom.sqlite3"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE read_receipts (session_id TEXT, claim_id TEXT)")
    conn.commit()
    conn.close()

    result = l7_check(
        "proceed",
        session_id="s1",
        claim_ids=["unread-claim"],
        db_path=db,
    )
    assert result is not None
    assert "L7" in result
    assert "unread-claim" in result


def test_permission_allowed_default():
    """Skills from default_skills are allowed."""
    assert permission_allowed("dom-memory", enabled=True) is True
    assert permission_allowed("sqlite-migration", enabled=True) is True


def test_permission_unknown_skill_denied():
    """A skill that is not assigned is denied when the gate is enabled."""
    assert permission_allowed("not-a-real-skill", enabled=True) is False


def test_permission_disabled():
    """A disabled permission gate allows everything."""
    assert permission_allowed("not-a-real-skill", enabled=False) is True


def test_gate_stats_populated():
    """Every call returns the full stats dict."""
    r = run_gates(user_message="test", dom_context=BARE_BRIEF, session_id="stats-1")
    for key in ("tau_dedup", "l7_warn", "perm_deny", "skill_queue"):
        assert key in r["gate_stats"]


def test_skill_queue_appended():
    """The CAP of the CURRENT line selects a skill and renders it."""
    r = run_gates(user_message="status", dom_context=BRIEF, session_id="queue-1")
    assert r["queue"] == ["sqlite-migration"]
    assert "sqlite-migration" in r["inject"]
    assert r["gate_stats"]["skill_queue"] == 1


def test_brief_without_step_keeps_context():
    """A brief with no CURRENT/CAP has no queue but is still injected."""
    r = run_gates(user_message="status", dom_context=BARE_BRIEF, session_id="queue-2")
    assert r["queue"] == []
    assert BARE_BRIEF in r["inject"]


def test_warnings_are_a_list():
    r = run_gates(user_message="test", dom_context="")
    assert isinstance(r["warnings"], list)
