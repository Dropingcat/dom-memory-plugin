"""Tests for llm_context — plan discovery, budget, and build_context wiring.

Run with: cd <project_root> && python -m pytest hermes/tests/test_llm_context.py -v
"""
import json
import sys
import time
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

from hermes.hooks import llm_context
from hermes.hooks.llm_context import (
    build_context,
    discussion_from_messages,
    newest_plan_file,
    read_stamp,
    stamp_path,
)


def test_discussion_from_messages_text_and_parts():
    messages = [
        {"role": "system", "content": "ignored"},
        {"role": "user", "content": "make a plan"},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "step one"},
                {"type": "tool-call", "tool": "read"},
                {"type": "text", "text": "step two"},
            ],
        },
        {"role": "tool", "content": "tool output"},
    ]
    text = discussion_from_messages(messages)
    assert "User: make a plan" in text
    assert "Assistant: step one\nstep two" in text
    assert "ignored" not in text
    assert "tool output" not in text


def test_discussion_from_messages_budget():
    huge = "x" * (llm_context.DISCUSSION_MAX_CHARS + 500)
    text = discussion_from_messages([{"role": "user", "content": huge}])
    assert len(text) <= llm_context.DISCUSSION_MAX_CHARS + len("User: ")


def test_newest_plan_file_picks_newest(tmp_path):
    import os

    older = tmp_path / "2026-01-01_000000-old.md"
    newer = tmp_path / "2026-01-02_000000-new.md"
    older.write_text("old", encoding="utf-8")
    newer.write_text("new", encoding="utf-8")
    now = time.time()
    os.utime(older, (now - 100, now - 100))
    os.utime(newer, (now - 10, now - 10))
    assert newest_plan_file([tmp_path], now=now) == newer


def test_newest_plan_file_ignores_stale_and_non_md(tmp_path):
    stale = tmp_path / "stale.md"
    stale.write_text("stale", encoding="utf-8")
    old = time.time() - 3600
    import os

    os.utime(stale, (old, old))
    (tmp_path / "notes.txt").write_text("not a plan", encoding="utf-8")
    assert newest_plan_file([tmp_path], now=time.time()) is None


def test_read_stamp_roundtrip(tmp_path):
    plan = tmp_path / "plan.md"
    plan.write_text("# plan", encoding="utf-8")
    stamp_path(plan).write_text(
        json.dumps({"session": "s1", "digest": "abc"}), encoding="utf-8"
    )
    assert stamp_path(plan).name == "plan.md.dom.json"
    stamp = read_stamp(plan)
    assert stamp == {"session": "s1", "digest": "abc"}


def test_fit_budget_keeps_head_and_tail():
    text = "HEAD" + ("x" * 5000) + "TAIL"
    fitted = llm_context._fit_budget(text, budget=1000)
    assert len(fitted) == 1000
    assert fitted.startswith("HEAD")
    assert fitted.endswith("TAIL")
    assert "compressed" in fitted


def test_build_context_without_memory(tmp_path):
    """No database, no plan: an empty context, never an error."""
    result = build_context(
        user_message="",
        directory=tmp_path / "run",
        plan_dir=tmp_path / "plans",
        apply_gates=False,
    )
    assert result["dom_context"] == ""
    assert result["raw_context"] == ""
    assert result["blocked"] is False
    assert result["warnings"] == []


def test_build_context_skips_plan_discovery_for_plan_agent(tmp_path, monkeypatch):
    calls = []

    def fake_discover(**kwargs):
        calls.append(kwargs)
        return "SHOULD NOT HAPPEN"

    monkeypatch.setattr(llm_context, "_discover_and_ingest", fake_discover)
    result = build_context(
        user_message="",
        agent="plan",
        directory=tmp_path / "run",
        plan_dir=tmp_path / "plans",
        apply_gates=False,
    )
    assert calls == []
    assert "SHOULD NOT HAPPEN" not in result["dom_context"]


def test_build_context_ingests_plan_file(tmp_path, monkeypatch):
    """A fresh plan file reaches the memory and the brief names its task."""
    monkeypatch.setenv("DOM_AUTOSTART", "1")
    monkeypatch.setenv("DOM_CHECK_EVERY", "999")
    run_dir = tmp_path / "run"
    plan_dir = tmp_path / "plans"
    plan_dir.mkdir()
    plan = plan_dir / "2026-11-30_120000-demo.md"
    plan.write_text(
        "# Plan\n\n1. Wire the gate pipeline\n1.1 Cover the L7 probe with tests\n",
        encoding="utf-8",
    )

    result = build_context(
        user_message="build the gate pipeline",
        session_id="plan-ingest-test",
        directory=run_dir,
        plan_dir=plan_dir,
        apply_gates=False,
    )

    assert (run_dir / "dom.sqlite3").is_file(), "memory should autostart"
    assert "Wire the gate pipeline" in result["dom_context"]
    assert read_stamp(plan) is not None, "the plan file is consumed"

    # The same session does not re-ingest the same plan on the next turn.
    second = build_context(
        user_message="continue",
        session_id="plan-ingest-test",
        directory=run_dir,
        plan_dir=plan_dir,
        apply_gates=False,
    )
    assert "The approved plan was saved" not in second["raw_context"]


def test_build_context_applies_gates(tmp_path):
    """apply_gates=True routes the raw context through run_gates."""
    result = build_context(
        user_message="status",
        session_id="gated-test",
        directory=tmp_path / "run",
        plan_dir=tmp_path / "plans",
        apply_gates=True,
    )
    assert "gate_result" in result
    assert "blocked" in result
    assert result["gate_result"].get("gate_stats", {}).get("tau_dedup") == 0
