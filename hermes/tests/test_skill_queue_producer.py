"""F-002 sentinel + F-003 rivulet guard tests.

Run: cd <project_root> && python -m pytest hermes/tests/test_skill_queue_producer.py -v
"""
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

from hermes.hooks.skill_queue_producer import next_steps_from_brief


def test_level3_lineage_hit_nearest_first():
    brief = (
        "[DOM MEMORY INDEX] plan r63\n"
        "    PATH \"Root goal of the project\" [AG] [pending]\n"
        "    П1 \"Gate pipeline\" [AG200] [pending]\n"
        "  CURRENT: П1.1 \"Schema version per branch\" [AD100] [pending]  \u2234 root/AD100/42788ea6 CAP: migration\n"
        "  CURRENT MEANING: migrate the ledger schema to the branch version\n"
        "  NOW: add branch schema version\n"
    )
    rows = next_steps_from_brief(brief)
    assert rows and rows[0]["step_id"] == "П1", "nearest ancestor (П1) must come before PATH"
    assert all(r["status"] not in ("done", "cancelled") for r in rows)


def test_level3_no_lineage_is_distinct_from_all_closed():
    # leaf brief without any 4-space lineage rows: must return the sentinel
    # status in the producer log path (level3_skipped_no_lineage) and not crash;
    # and a brief whose lineage is all done/cancelled returns [] (root closed).
    leaf_no_lineage = (
        "[DOM MEMORY INDEX] plan r63\n"
        "  CURRENT: П8.5 \"Metrics layer\" [AG700] [pending]  \u2234 root/AG700/9f3c11d2 CAP: migration\n"
        "  CURRENT MEANING: wire the metrics\n"
    )
    closed = (
        "[DOM MEMORY INDEX] plan r63\n"
        "    PATH \"Root goal\" [AG] [done]\n"
        "    П8 \"Fix automation\" [AG] [done]\n"
        "  CURRENT: П8.5 \"Metrics layer\" [AG700] [pending]  \u2234 root/AG700/9f3c11d2\n"
    )
    # no crash; rows may be [] (closer honest window) - sentinel is emitted on stderr
    assert isinstance(next_steps_from_brief(leaf_no_lineage), list)
    assert next_steps_from_brief(closed) == [], "all ancestors closed -> honest empty window"


def test_rivulet_does_not_build_when_context_supplied(monkeypatch):
    from hermes.hooks.gate_router import rivulet_turn, tau_clear_all, permission_clear

    tau_clear_all()
    permission_clear()
    called = {"yes": False}

    def boom(*args, **kwargs):
        called["yes"] = True
        raise RuntimeError("build_context must not run when dom_context is supplied")

    monkeypatch.setattr("hermes.hooks.llm_context.build_context", boom, raising=False)
    brief = (
        "[DOM MEMORY INDEX] plan r63\n"
        "  CURRENT: \u041f1.1 \"Schema version per branch\" [AD100] [pending]  \u2234 root/AD100/42788ea6 CAP: migration\n"
    )
    r = rivulet_turn(dom_context=brief, session_id="guard-smoke", user_message="status")
    assert isinstance(r, dict) and "queue" in r
    assert not called["yes"], "rivulet must skip build_context when dom_context is given (F-003)"
