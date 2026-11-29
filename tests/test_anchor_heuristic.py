"""Tests for L1 Heuristic Runner (scripts/eanchor_heuristic.py)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from eanchor_heuristic import (  # noqa: E402
    HEURISTIC_REGISTRY,
    PHASE_1,
    PHASE_2,
    PHASE_3,
    HeuristicResult,
    HeuristicBundle,
    execute_heuristic,
    run_heuristics,
)


class TestRegistry(unittest.TestCase):
    def test_registry_has_all_heuristics(self):
        """All 7 E14-E20 in HEURISTIC_REGISTRY."""
        for hid in ("E14", "E15", "E16", "E17", "E18", "E19", "E20"):
            with self.subTest(hid=hid):
                self.assertIn(hid, HEURISTIC_REGISTRY)

    def test_registry_values_are_callable(self):
        """Each registry entry is a callable."""
        for hid, fn in HEURISTIC_REGISTRY.items():
            with self.subTest(hid=hid):
                self.assertTrue(callable(fn), f"{hid} should be callable")

    def test_phase_structure(self):
        """PHASE_1 has 4 items, E20 in PHASE_3."""
        self.assertEqual(len(PHASE_1), 4)
        self.assertIn("E20", PHASE_3)

    def test_phase2_structure(self):
        """PHASE_2 maps E14→E19."""
        self.assertIn("E14", PHASE_2)
        self.assertEqual(PHASE_2["E14"], "E19")


class TestExecuteHeuristic(unittest.TestCase):
    def test_fallback_and_unknown_heuristic(self):
        """Fallback: unknown heuristic returns UNSUPPORTED with weight=0; known heuristics always return weight in [0,1]."""

        # Case 1: valid heuristic with normal input — normal execution
        result = execute_heuristic("E14", {"concept_id": "c1", "claim_text": "bad input"})
        self.assertIsInstance(result, HeuristicResult)
        self.assertEqual(result.heuristic_id, "E14")
        self.assertGreaterEqual(result.weight, 0.0)
        self.assertLessEqual(result.weight, 1.0)

        # Case 2: unknown heuristic triggers fallback — UNSUPPORTED, weight=0
        result = execute_heuristic("E99", {"concept_id": "c1", "name": "test"})
        self.assertIsInstance(result, HeuristicResult)
        self.assertEqual(result.heuristic_id, "E99")
        self.assertEqual(result.verdict, "UNSUPPORTED")
        self.assertEqual(result.weight, 0.0)
        self.assertGreater(len(result.blind_spots), 0)

    def test_verdict_is_expected_string(self):
        """Verdict is one of OVERKILL, NOT_OVERKILL, UNCERTAIN, UNSUPPORTED."""
        result = execute_heuristic("E14", {"concept_id": "c1"})
        self.assertIn(result.verdict, ("OVERKILL", "NOT_OVERKILL", "UNCERTAIN", "UNSUPPORTED"))


class TestRunHeuristics(unittest.TestCase):
    def test_heuristic_bundle_confidence(self):
        """run_heuristics returns bundle with confidence in [0,1] and >=5 verdicts."""
        concept = {"concept_id": "c1", "claim_text": "test concept"}
        bundle = run_heuristics(concept)

        self.assertIsInstance(bundle, HeuristicBundle)
        self.assertGreaterEqual(bundle.confidence, 0.0)
        self.assertLessEqual(bundle.confidence, 1.0)
        self.assertGreaterEqual(len(bundle.verdicts), 5)

    def test_bundle_blind_spots_is_list(self):
        """Bundle blind_spots is a list."""
        bundle = run_heuristics({"concept_id": "c1"})
        self.assertIsInstance(bundle.blind_spots, list)

    def test_bundle_has_concept_id(self):
        """Bundle.concept_id matches input."""
        bundle = run_heuristics({"concept_id": "my-concept"})
        self.assertEqual(bundle.concept_id, "my-concept")


if __name__ == "__main__":
    unittest.main()