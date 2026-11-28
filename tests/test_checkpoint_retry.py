#!/usr/bin/env python3
"""tests/test_checkpoint_retry.py — тесты retry-1 логики."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from checkpoint_collector import compute_metrics
from checkpoint_learn import compute_learning


class TestRetryMetrics:
    def test_ingested_retry_not_queued(self):
        """ingested_retry не считается queued."""
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 5,
             "outcome": "ingested_retry", "session": "s1"},
            {"event": "checkpoint", "claim_id": "c2", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"},
        ]
        m = compute_metrics(entries)
        assert m["queued_ratio"] == 0.0
        assert m["total_checkpoints"] == 2

    def test_queued_conflict_retried_is_queued(self):
        """queued_conflict_retried считается queued (retry не помог)."""
        entries = [
            {"event": "checkpoint", "claim_id": "null", "latency_ms": 5,
             "outcome": "queued_conflict_retried", "session": "s1",
             "extra": {"retried": True, "retry_revision": "r12"}},
        ]
        m = compute_metrics(entries)
        assert m["queued_ratio"] == 1.0
        assert m["total_checkpoints"] == 1

    def test_mixed_retry_metrics(self):
        """Смешанные outcomes — корректный queued_ratio."""
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 5,
             "outcome": "ingested_retry", "session": "s1"},
            {"event": "checkpoint", "claim_id": "c2", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"},
            {"event": "checkpoint", "claim_id": "null", "latency_ms": 5,
             "outcome": "queued_conflict_retried", "session": "s2"},
        ]
        m = compute_metrics(entries)
        assert m["queued_ratio"] == pytest.approx(0.3333, 0.001)
        assert m["outcomes"]["ingested_retry"] == 1

    def test_retry_learning_high_success(self):
        """Высокая доля ingested_retry → рекомендация не нужна (при достаточном покрытии)."""
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 5,
             "outcome": "ingested_retry", "session": "s1"},
            {"event": "checkpoint", "claim_id": "c2", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"},
        ]
        efficiency = {"summary": {"avg_clarifications_per_item": 1.0}}
        learning = compute_learning(entries, efficiency)
        # 2 checkpoints, 1 session = достаточно покрытие
        assert "норме" in learning["recommendation"]

    def test_retry_recommendation_when_all_fail(self):
        """Все retry упали → рекомендация проверить base_revision."""
        entries = [
            {"event": "checkpoint", "claim_id": "null", "latency_ms": 5,
             "outcome": "queued_conflict_retried", "session": "s1",
             "extra": {"retried": True}},
            {"event": "checkpoint", "claim_id": "null", "latency_ms": 5,
             "outcome": "queued_conflict_retried", "session": "s2",
             "extra": {"retried": True}},
        ]
        efficiency = {"summary": {}}
        learning = compute_learning(entries, efficiency)
        assert "не записываются" in learning["recommendation"]
        assert "base_revision" in learning["next_action"]