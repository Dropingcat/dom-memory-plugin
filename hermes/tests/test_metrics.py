"""Tests for metrics.py — read-only metric aggregation over turn events.

Run: cd <project_root> && python -m pytest hermes/tests/test_metrics.py -v
"""
import json
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

from hermes.hooks.metrics import (
    PHASE_UNKNOWN,
    get_computational,
    get_metrics,
    get_strategic,
    load_events,
)


def _write_lines(path: Path, records: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def test_tau_efficiency_computed(tmp_path):
    events = [
        {"ts": "2026-11-30T10:00:00", "skill": "tau_gate", "action": "skip"},
        {"ts": "2026-11-30T10:01:00", "skill": "sqlite-migration", "action": "inject"},
        {"ts": "2026-11-30T10:02:00", "skill": "tau_gate", "action": "skip"},
    ]
    _write_lines(tmp_path / "feedback.jsonl", events)
    result = get_computational(tmp_path)
    assert result["tau_gate_idle"] == 2
    assert result["tau_gate_emit"] == 1
    assert result["tau_gate_efficiency"] == (2 / 3)


def test_skills_reduction_and_queue_rate(tmp_path):
    events = [
        {"ts": "2026-11-30T10:00:00", "skill": "sqlite-migration", "action": "inject"},
        {"ts": "2026-11-30T10:01:00", "skill": "sqlite-migration", "action": "inject"},
        {"ts": "2026-11-30T10:02:00", "skill": "pubchem-database", "action": "inject"},
        {"ts": "2026-11-30T10:03:00", "skill": "dom-memory", "action": "load"},
    ]
    _write_lines(tmp_path / "feedback.jsonl", events)
    result = get_computational(tmp_path)
    assert result["skills_reduction_pct"] == 2 / 3  # 2 queued of 3 distinct inject+load
    assert result["queue_hit_rate"] == 1.0  # every injected skill was queued


def test_empty_events_yield_none(tmp_path):
    result = get_computational(tmp_path)
    assert result["tau_gate_efficiency"] is None
    assert result["skills_reduction_pct"] is None
    assert result["phase_unknown_rate"] is None
    assert result["avg_hook_duration_ms"] is None


def test_phase_counts(tmp_path):
    events = [
        {"ts": "2026-11-30T10:00:00", "user_message_preview": "fix the gate pipeline"},
        {"ts": "2026-11-30T10:01:00", "user_message_preview": ""},
        {"ts": "2026-11-30T10:02:00", "user_message_preview": "write a claim"},
    ]
    _write_lines(tmp_path / "obs-20261130-smoke.jsonl", events)
    result = get_computational(tmp_path)
    assert result["phase_unknown_rate"] == (1 / 3)


def test_strategic_trend_rows(tmp_path):
    events = [{"ts": "2026-11-28T10:00:00", "skill": "tau_gate", "action": "skip"},
              {"ts": "2026-11-29T10:00:00", "skill": "sqlite-migration", "action": "inject"},
              {"ts": "2026-11-30T10:00:00", "skill": "tau_gate", "action": "inject"}]
    _write_lines(tmp_path / "feedback.jsonl", events)
    result = get_strategic(tmp_path)
    assert result["window_days"] == 3
    assert len(result["tau_efficiency_trend"]) >= 2


def test_load_events_merges_sources(tmp_path):
    _write_lines(tmp_path / "obs-20261130-a.jsonl", [{"ts": "2026-11-30T10:00:00", "kind": "obs"}])
    _write_lines(tmp_path / "feedback.jsonl", [{"ts": "2026-11-30T10:01:00", "kind": "fb"}])
    loaded = load_events(tmp_path)
    assert len(loaded) == 2
    kinds = {event["kind"] for event in loaded}
    assert kinds == {"obs", "fb"}


def test_get_metrics_shape(tmp_path):
    result = get_metrics(tmp_path)
    assert set(result.keys()) == {"operational", "computational", "strategic"}
    assert "turns" in result["operational"]
    assert "tau_gate_efficiency" in result["computational"]


def test_phase_unknown_constant():
    assert PHASE_UNKNOWN == "unknown"
