#!/usr/bin/env python3
"""tests/test_checkpoint_collector.py — тесты для checkpoint_collector."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from checkpoint_collector import collect_checkpoints, compute_metrics, update_efficiency_metrics  # noqa: E402


def _write_log(log_path, entries):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")


class TestCollector:
    def test_empty_log(self, tmp_path):
        entries = collect_checkpoints(tmp_path / "watcher.log")
        assert entries == []

    def test_no_checkpoint_events_ignored(self, tmp_path):
        log = tmp_path / "watcher.log"
        _write_log(log, [{"event": "plan_ingest", "revision": "r1"}])
        entries = collect_checkpoints(log)
        assert entries == []

    def test_collects_checkpoint_events(self, tmp_path):
        log = tmp_path / "watcher.log"
        _write_log(log, [
            {"event": "checkpoint", "claim_id": "cl1", "latency_ms": 10},
            {"event": "checkpoint", "claim_id": "cl2", "latency_ms": 20},
        ])
        entries = collect_checkpoints(log)
        assert len(entries) == 2
        assert entries[0]["claim_id"] == "cl1"

    def test_compute_metrics_empty(self):
        m = compute_metrics([])
        assert m["total_checkpoints"] == 0
        assert m["success_rate"] == 0.0
        assert m["warnings"] == []

    def test_compute_metrics_success_rate(self):
        entries = [
            {"event": "checkpoint", "claim_id": "cl1", "latency_ms": 10, "session": "s1"},
            {"event": "checkpoint", "claim_id": "cl2", "latency_ms": 20, "session": "s1"},
            {"event": "checkpoint", "claim_id": "null", "latency_ms": 30, "session": "s2"},
        ]
        m = compute_metrics(entries)
        assert m["total_checkpoints"] == 3
        assert m["success_rate"] == pytest.approx(0.6667, 0.001)  # 2 успешных из 3
        assert m["session_count"] == 2

    def test_compute_metrics_latency(self):
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 10, "session": "s1"},
            {"event": "checkpoint", "claim_id": "c2", "latency_ms": 50, "session": "s1"},
            {"event": "checkpoint", "claim_id": "c3", "latency_ms": 100, "session": "s1"},
            {"event": "checkpoint", "claim_id": "c4", "latency_ms": 200, "session": "s1"},
        ]
        m = compute_metrics(entries)
        assert m["avg_latency_ms"] == 90.0
        assert m["p95_latency_ms"] == 200.0

    def test_compute_metrics_outcomes(self):
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"},
            {"event": "checkpoint", "claim_id": "c2", "latency_ms": 5,
             "outcome": "unchanged", "session": "s1"},
            {"event": "checkpoint", "claim_id": "c3", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"},
        ]
        m = compute_metrics(entries)
        assert m["outcomes"] == {"ingested": 2, "unchanged": 1}

    def test_warning_high_latency(self, tmp_path):
        entries = [
            {"event": "checkpoint", "claim_id": "c", "latency_ms": 150, "session": "s"},
            {"event": "checkpoint", "claim_id": "c", "latency_ms": 200, "session": "s"},
        ]
        m = compute_metrics(entries)
        assert any("HIGH_LATENCY" in w for w in m["warnings"])

    def test_warning_low_success(self, tmp_path):
        entries = [
            {"event": "checkpoint", "claim_id": "null", "latency_ms": 10, "session": "s1"},
            {"event": "checkpoint", "claim_id": "null", "latency_ms": 10, "session": "s1"},
        ]
        m = compute_metrics(entries)
        assert any("LOW_SUCCESS" in w for w in m["warnings"])

    def test_update_efficiency_metrics(self, tmp_path):
        """update_efficiency_metrics добавляет checkpoint_metrics и рекомендации."""
        metrics_path = tmp_path / "efficiency-metrics.json"
        metrics_path.write_text(json.dumps({
            "summary": {"avg_clarifications_per_item": 3.0}
        }))
        
        update_efficiency_metrics({
            "total_checkpoints": 3,  # < 5 -> триггер рекомендации
            "avg_latency_ms": 30.0,
            "p95_latency_ms": 100.0,
            "success_rate": 1.0,
            "warnings": [],
        }, metrics_path)
        
        data = json.loads(metrics_path.read_text())
        assert "checkpoint_metrics" in data
        assert data["checkpoint_metrics"]["total"] == 3
        assert "recommendations" in data
        assert len(data["recommendations"]) == 1

    def test_invalid_json_ignored(self, tmp_path):
        """Невалидные строки в watcher.log не ломают сбор."""
        log = tmp_path / "watcher.log"
        log.write_text("not json\n{\"event\": \"checkpoint\", \"claim_id\": \"c\"}\nstill not json\n")
        entries = collect_checkpoints(log)
        assert len(entries) == 1
        assert entries[0]["claim_id"] == "c"

    def test_queued_ratio_zero(self):
        """Без queued событий queued_ratio = 0.0."""
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"},
        ]
        m = compute_metrics(entries)
        assert m["queued_ratio"] == 0.0

    def test_queued_ratio_high_warning(self, tmp_path):
        """queued_ratio > 0.5 даёт WARNING."""
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "outcome": "ingested", "latency_ms": 5, "session": "s1"},
            {"event": "checkpoint", "claim_id": "c2", "outcome": "queued", "latency_ms": 5, "session": "s1"},
            {"event": "checkpoint", "claim_id": "c3", "outcome": "queued", "latency_ms": 5, "session": "s1"},
        ]
        m = compute_metrics(entries)
        assert m["queued_ratio"] == pytest.approx(0.6667, 0.001)
        assert any("HIGH_QUEUED_RATIO" in w for w in m["warnings"])