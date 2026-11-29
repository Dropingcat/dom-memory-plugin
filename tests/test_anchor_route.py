"""Tests for L3 Route Decider (scripts/eanchor_route.py)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from eanchor_route import RouteDecision, decide_route  # noqa: E402
from eanchor_weight import WeightMatrix  # noqa: E402


class TestDecideRoute(unittest.TestCase):
    """Test decide_route for each verdict branch."""

    def test_adopt_rationale(self):
        """ADOPT verdict → "0.85" in rationale, ≥1 next_step."""
        matrix = WeightMatrix(
            schema_version="1.0",
            concept_id="test_adopt",
            heuristics={
                "E14": {"weight": 0.85, "verdict": "OVERKILL",
                        "sources_cited": 2, "blind_spots": []},
                "E19": {"weight": 0.85, "verdict": "OVERKILL",
                        "sources_cited": 1, "blind_spots": []},
            },
            branches={
                "A_taxonomy": 0.85,
                "B_architecture": 0.60,
                "C_research": 0.70,
            },
            verdict="ADOPT",
            confidence=0.85,
        )
        decision = decide_route(matrix)
        self.assertEqual(decision.verdict, "ADOPT")
        self.assertIn("0.85", decision.rationale)
        self.assertGreaterEqual(len(decision.next_steps), 1)

    def test_adapt_strategy(self):
        """ADAPT verdict → adapt_strategy=="CONFLICT", "adapter" in next_steps."""
        # E15 says OVERKILL, E16 says NOT_OVERKILL → CONFLICT
        matrix = WeightMatrix(
            schema_version="1.0",
            concept_id="test_adapt",
            heuristics={
                "E14": {"weight": 0.60, "verdict": "NOT_OVERKILL",
                        "sources_cited": 1, "blind_spots": []},
                "E15": {"weight": 0.90, "verdict": "OVERKILL",
                        "sources_cited": 2, "blind_spots": []},
                "E16": {"weight": 0.30, "verdict": "NOT_OVERKILL",
                        "sources_cited": 1, "blind_spots": []},
                "E17": {"weight": 0.50, "verdict": "UNCERTAIN",
                        "sources_cited": 1, "blind_spots": []},
                "E18": {"weight": 0.60, "verdict": "NOT_OVERKILL",
                        "sources_cited": 1, "blind_spots": []},
                "E19": {"weight": 0.50, "verdict": "NOT_OVERKILL",
                        "sources_cited": 1, "blind_spots": []},
                "E20": {"weight": 0.50, "verdict": "UNCERTAIN",
                        "sources_cited": 1, "blind_spots": []},
            },
            branches={
                "A_taxonomy": 0.57,
                "B_architecture": 0.78,
                "C_research": 0.64,
            },
            verdict="ADAPT",
            confidence=0.60,
        )
        decision = decide_route(matrix)
        self.assertEqual(decision.verdict, "ADAPT")
        self.assertEqual(decision.adapt_strategy, "CONFLICT")
        self.assertTrue(
            any("adapter" in s for s in decision.next_steps),
            f"Expected 'adapter' in one of next_steps: {decision.next_steps}",
        )

    def test_reject_blockers(self):
        """REJECT verdict → ≥1 blocker."""
        matrix = WeightMatrix(
            schema_version="1.0",
            concept_id="test_reject",
            heuristics={
                "E14": {"weight": 0.10, "verdict": "NOT_OVERKILL",
                        "sources_cited": 0, "blind_spots": ["Нет подтверждения"]},
                "E19": {"weight": 0.20, "verdict": "NOT_OVERKILL",
                        "sources_cited": 0, "blind_spots": ["Противоречит литературе"]},
            },
            branches={
                "A_taxonomy": 0.13,
                "B_architecture": 0.30,
                "C_research": 0.50,
            },
            verdict="REJECT",
            confidence=0.20,
        )
        decision = decide_route(matrix)
        self.assertEqual(decision.verdict, "REJECT")
        self.assertGreaterEqual(len(decision.blockers), 1)

    def test_defer_condition(self):
        """DEFER verdict → "Нет источников" in rationale."""
        matrix = WeightMatrix(
            schema_version="1.0",
            concept_id="test_defer",
            heuristics={
                "E14": {"weight": 0.50, "verdict": "UNCERTAIN",
                        "sources_cited": 0, "blind_spots": []},
                "E15": {"weight": 0.40, "verdict": "UNCERTAIN",
                        "sources_cited": 0, "blind_spots": []},
            },
            branches={
                "A_taxonomy": 0.50,
                "B_architecture": 0.40,
                "C_research": 0.60,
            },
            verdict="DEFER",
            confidence=0.40,
        )
        decision = decide_route(matrix)
        self.assertEqual(decision.verdict, "DEFER")
        self.assertIn("Нет источников", decision.rationale)


if __name__ == "__main__":
    unittest.main()