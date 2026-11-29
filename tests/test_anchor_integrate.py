"""Tests for L4 Integration Handler (scripts/eanchor_integrate.py).

TDD: RED → GREEN.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from eanchor_route import RouteDecision
from eanchor_integrate import IntegrationEvent, integrate, integrate_adopt, integrate_reject


class TestAdoptCreatesEvent(unittest.TestCase):
    """ADOPT verdict → plan_item_id is not None, hook_triggered=True."""

    def test_adopt_creates_event(self):
        decision = RouteDecision(
            verdict="ADOPT",
            rationale="Adopted per weight matrix.",
            next_steps=["Implement"],
        )
        concept = {"id": "concept_adopt_001", "title": "Test Concept"}
        event = integrate(decision, concept)
        self.assertIsNotNone(
            event.plan_item_id,
            "ADOPT should set plan_item_id",
        )
        self.assertTrue(
            event.hook_triggered,
            "ADOPT should trigger hook_triggered=True",
        )
        self.assertEqual(
            event.errors,
            [],
            "ADOPT should produce no errors",
        )


class TestRejectHasArchive(unittest.TestCase):
    """REJECT verdict → archived_claim_id is not None, hook_triggered=False."""

    def test_reject_has_archive(self):
        decision = RouteDecision(
            verdict="REJECT",
            rationale="Rejected per blockers.",
            blockers=["No evidence"],
        )
        concept = {"id": "concept_rej_001", "title": "Bad Concept"}
        event = integrate(decision, concept)
        self.assertIsNotNone(
            event.archived_claim_id,
            "REJECT should set archived_claim_id",
        )
        self.assertFalse(
            event.hook_triggered,
            "REJECT should set hook_triggered=False",
        )
        self.assertEqual(
            event.errors,
            [],
            "REJECT should produce no errors",
        )


if __name__ == "__main__":
    unittest.main()