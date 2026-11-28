#!/usr/bin/env python3
"""tests/test_checkpoint_learn.py — тесты для closed loop обучения."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from checkpoint_learn import compute_learning, recommend_clarification_threshold


class TestLearning:
    def test_no_checkpoints(self):
        learning = compute_learning([], {})
        assert learning["checkpoint_count"] == 0
        assert "не созданы" in learning["recommendation"]

    def test_few_checkpoints_high_clarifications(self):
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 10,
             "outcome": "ingested", "session": "s1"},
        ]
        efficiency = {
            "summary": {"total_items": 1, "total_clarifications": 3,
                        "avg_clarifications_per_item": 3.0},
            "items": [{"user_clarifications": 3}],
        }
        learning = compute_learning(entries, efficiency)
        assert "уточнений" in learning["recommendation"]
        assert "Увеличить" in learning["next_action"]

    def test_many_checkpoints_few_clarifications(self):
        entries = [
            {"event": "checkpoint", "claim_id": f"c{i}", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"}
            for i in range(12)
        ]
        efficiency = {
            "summary": {"total_items": 3, "total_clarifications": 1,
                        "avg_clarifications_per_item": 0.33},
            "items": [{"user_clarifications": 0}, {"user_clarifications": 1}],
        }
        learning = compute_learning(entries, efficiency)
        assert "избыточно" in learning["recommendation"]
        assert "Сократить" in learning["next_action"]

    def test_normal_metrics(self):
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 10,
             "outcome": "ingested", "session": "s1"},
            {"event": "checkpoint", "claim_id": "c2", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"},
        ]
        efficiency = {
            "summary": {"total_items": 2, "total_clarifications": 2,
                        "avg_clarifications_per_item": 1.0},
            "items": [{"user_clarifications": 1}, {"user_clarifications": 1}],
        }
        learning = compute_learning(entries, efficiency)
        assert "норме" in learning["recommendation"]

    def test_trend_falling(self):
        efficiency = {
            "items": [
                {"user_clarifications": 3},
                {"user_clarifications": 2},
                {"user_clarifications": 1},
            ]
        }
        learning = compute_learning([], efficiency)
        assert learning["trend"] == "falling"

    def test_trend_rising(self):
        efficiency = {
            "items": [
                {"user_clarifications": 1},
                {"user_clarifications": 2},
                {"user_clarifications": 3},
            ]
        }
        learning = compute_learning([], efficiency)
        assert learning["trend"] == "rising"

    def test_trend_stable(self):
        efficiency = {
            "items": [
                {"user_clarifications": 2},
                {"user_clarifications": 2},
            ]
        }
        learning = compute_learning([], efficiency)
        assert learning["trend"] == "stable"

    def test_high_queued_ratio_learning(self):
        """queued_ratio > 0.6 даёт рекомендацию проверить base_revision."""
        entries = [
            {"event": "checkpoint", "claim_id": "c1", "latency_ms": 5,
             "outcome": "queued", "session": "s1"},
            {"event": "checkpoint", "claim_id": "c2", "latency_ms": 5,
             "outcome": "queued", "session": "s1"},
            {"event": "checkpoint", "claim_id": "c3", "latency_ms": 5,
             "outcome": "ingested", "session": "s1"},
        ]
        efficiency = {
            "summary": {},
            "items": [],
        }
        learning = compute_learning(entries, efficiency)
        assert "не записываются" in learning["recommendation"]
        assert "base_revision" in learning["next_action"]


class TestThreshold:
    def test_high_coverage_low_clar(self):
        rec = recommend_clarification_threshold({
            "total_items": 10, "checkpoint_count": 9,
            "avg_clarifications": 1.0,
        })
        assert rec["proposed_threshold"] == 1.5
        assert rec["coverage_ratio"] == 0.9

    def test_low_coverage(self):
        rec = recommend_clarification_threshold({
            "total_items": 10, "checkpoint_count": 3,
            "avg_clarifications": 2.0,
        })
        assert rec["proposed_threshold"] == 3.0

    def test_no_change_needed(self):
        rec = recommend_clarification_threshold({
            "total_items": 5, "checkpoint_count": 3,
            "avg_clarifications": 1.5,
        })
        assert rec["proposed_threshold"] is None