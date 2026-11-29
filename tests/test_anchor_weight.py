"""Tests for L2 Weight Matrix Builder (scripts/eanchor_weight.py)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from eanchor_heuristic import HeuristicResult, HeuristicBundle  # noqa: E402
from eanchor_weight import (  # noqa: E402
    WEIGHT_MATRIX_SCHEMA,
    WeightMatrix,
    clamp,
    compute_weights,
    validate_matrix,
)


class TestClamp(unittest.TestCase):
    def test_clamp_out_of_range(self):
        """clamp(1.5)=1.0, clamp(-0.5)=0.0, clamp(0.5)=0.5."""
        self.assertEqual(clamp(1.5), 1.0)
        self.assertEqual(clamp(-0.5), 0.0)
        self.assertEqual(clamp(0.5), 0.5)

    def test_clamp_at_boundaries(self):
        """clamp at exact boundaries returns the same value."""
        self.assertEqual(clamp(0.0), 0.0)
        self.assertEqual(clamp(1.0), 1.0)


class TestComputeWeights(unittest.TestCase):
    def _make_result(self, hid, verdict, weight, sources_cited=0, blind_spots=None):
        return HeuristicResult(
            heuristic_id=hid,
            verdict=verdict,
            weight=weight,
            sources_cited=sources_cited,
            blind_spots=blind_spots or [],
        )

    def test_adopt_verdict(self):
        """branch_A=0.9 > 0.7 → verdict ADOPT."""
        bundle = HeuristicBundle(
            concept_id="c1",
            verdicts={
                "E14": self._make_result("E14", "OVERKILL", 0.9, sources_cited=1),
                "E19": self._make_result("E19", "OVERKILL", 0.9, sources_cited=1),
                "E15": self._make_result("E15", "NOT_OVERKILL", 0.5, sources_cited=1),
                "E16": self._make_result("E16", "NOT_OVERKILL", 0.5),
                "E17": self._make_result("E17", "NOT_OVERKILL", 0.5),
                "E18": self._make_result("E18", "NOT_OVERKILL", 0.5),
                "E20": self._make_result("E20", "UNCERTAIN", 0.5),
            },
            confidence=0.7,
        )
        matrix = compute_weights(bundle)
        self.assertEqual(matrix.verdict, "ADOPT")
        self.assertAlmostEqual(matrix.branches["A_taxonomy"], 0.9)
        self.assertEqual(matrix.concept_id, "c1")

    def test_reject_verdict(self):
        """branch_A=0.2, branch_B=0.3 → verdict REJECT."""
        bundle = HeuristicBundle(
            concept_id="c2",
            verdicts={
                # branch_A: E14 only (weight 0.2, coeff 0.7) → 0.2*0.7/0.7 = 0.2
                "E14": self._make_result("E14", "NOT_OVERKILL", 0.2),
                # branch_B: E15*0.6 + E18*0.4 → 0.5*0.6 + 0.0*0.4 = 0.3
                "E15": self._make_result("E15", "UNCERTAIN", 0.5),
                "E18": self._make_result("E18", "NOT_OVERKILL", 0.0),
                "E16": self._make_result("E16", "NOT_OVERKILL", 0.5),
                "E17": self._make_result("E17", "NOT_OVERKILL", 0.5),
                "E20": self._make_result("E20", "UNCERTAIN", 0.5),
            },
            confidence=0.4,
        )
        matrix = compute_weights(bundle)
        self.assertEqual(matrix.verdict, "REJECT")
        self.assertAlmostEqual(matrix.branches["A_taxonomy"], 0.2)
        self.assertAlmostEqual(matrix.branches["B_architecture"], 0.3)

    def test_adapt_verdict(self):
        """branch_A=0.5 (0.4-0.7), branch_B=0.8 (>0.5) → verdict ADAPT."""
        bundle = HeuristicBundle(
            concept_id="c3",
            verdicts={
                # branch_A: E14*0.7 + no E19 → E14 weight=0.5: 0.5*0.7/0.7 = 0.5
                "E14": self._make_result("E14", "NOT_OVERKILL", 0.5),
                # branch_B: E15*0.6 + E18*0.4 → E15=0.5, E18=0.5: (0.3+0.2)/1.0 = 0.5... need 0.8
                # E15=1.0, E18=0.5: 0.6+0.2=0.8
                "E15": self._make_result("E15", "NOT_OVERKILL", 1.0),
                "E18": self._make_result("E18", "NOT_OVERKILL", 0.5),
                "E16": self._make_result("E16", "NOT_OVERKILL", 0.5),
                "E17": self._make_result("E17", "NOT_OVERKILL", 0.5),
                "E20": self._make_result("E20", "UNCERTAIN", 0.5),
            },
            confidence=0.6,
        )
        matrix = compute_weights(bundle)
        self.assertEqual(matrix.verdict, "ADAPT")
        self.assertAlmostEqual(matrix.branches["A_taxonomy"], 0.5)
        self.assertAlmostEqual(matrix.branches["B_architecture"], 0.8)

    def test_defer_verdict(self):
        """branch_A=0.5 (0.4-0.7), branch_B=0.3 (<=0.5) → verdict DEFER."""
        bundle = HeuristicBundle(
            concept_id="c4",
            verdicts={
                "E14": self._make_result("E14", "NOT_OVERKILL", 0.5),
                "E15": self._make_result("E15", "UNCERTAIN", 0.3),
                "E18": self._make_result("E18", "NOT_OVERKILL", 0.3),
                "E16": self._make_result("E16", "NOT_OVERKILL", 0.5),
                "E17": self._make_result("E17", "NOT_OVERKILL", 0.5),
                "E20": self._make_result("E20", "UNCERTAIN", 0.5),
            },
            confidence=0.5,
        )
        matrix = compute_weights(bundle)
        self.assertEqual(matrix.verdict, "DEFER")

    def test_pending_verdict_fallback(self):
        """Empty bundle → PENDING."""
        bundle = HeuristicBundle(
            concept_id="c5",
            verdicts={},
            confidence=0.0,
        )
        matrix = compute_weights(bundle)
        self.assertEqual(matrix.verdict, "PENDING")
        self.assertEqual(matrix.concept_id, "c5")

    def test_confidence_from_bundle(self):
        """WeightMatrix.confidence matches bundle confidence."""
        bundle = HeuristicBundle(
            concept_id="c1",
            verdicts={
                "E14": self._make_result("E14", "OVERKILL", 0.9),
                "E15": self._make_result("E15", "NOT_OVERKILL", 0.5),
                "E16": self._make_result("E16", "NOT_OVERKILL", 0.5),
                "E17": self._make_result("E17", "NOT_OVERKILL", 0.5),
                "E18": self._make_result("E18", "NOT_OVERKILL", 0.5),
                "E20": self._make_result("E20", "UNCERTAIN", 0.5),
            },
            confidence=0.75,
        )
        matrix = compute_weights(bundle)
        self.assertAlmostEqual(matrix.confidence, 0.75)


class TestValidateMatrix(unittest.TestCase):
    def test_validate_valid(self):
        """Valid matrix → [] errors."""
        matrix = WeightMatrix(
            schema_version="1.0",
            concept_id="c1",
            heuristics={
                "E14": {"weight": 0.9, "verdict": "OVERKILL", "sources_cited": 1, "blind_spots": []},
            },
            branches={"A_taxonomy": 0.5, "B_architecture": 0.6, "C_research": 0.7},
            verdict="ADOPT",
            confidence=0.8,
        )
        errors = validate_matrix(matrix)
        self.assertEqual(errors, [])

    def test_validate_invalid(self):
        """Invalid verdict + out-of-range branch → >= 2 errors."""
        matrix = WeightMatrix(
            schema_version="1.0",
            concept_id="c2",
            heuristics={
                "E14": {"weight": 1.5, "verdict": "OVERKILL", "sources_cited": 1, "blind_spots": []},
            },
            branches={"A_taxonomy": -0.1, "B_architecture": 0.6, "C_research": 1.2},
            verdict="INVALID_VERDICT",
            confidence=0.8,
        )
        errors = validate_matrix(matrix)
        self.assertGreaterEqual(len(errors), 2)

    def test_validate_out_of_range_weight(self):
        """Heuristic weight out of range → 1 error."""
        matrix = WeightMatrix(
            schema_version="1.0",
            concept_id="c3",
            heuristics={
                "E14": {"weight": 1.5, "verdict": "OVERKILL", "sources_cited": 1, "blind_spots": []},
            },
            branches={"A_taxonomy": 0.5, "B_architecture": 0.6, "C_research": 0.7},
            verdict="ADOPT",
            confidence=0.8,
        )
        errors = validate_matrix(matrix)
        self.assertIn("E14", errors[0])

    def test_validate_out_of_range_confidence(self):
        """Confidence out of range → 1 error."""
        matrix = WeightMatrix(
            schema_version="1.0",
            concept_id="c4",
            heuristics={},
            branches={"A_taxonomy": 0.5, "B_architecture": 0.6, "C_research": 0.7},
            verdict="ADOPT",
            confidence=1.5,
        )
        errors = validate_matrix(matrix)
        self.assertGreaterEqual(len(errors), 1)


class TestSchema(unittest.TestCase):
    def test_schema_is_dict(self):
        """WEIGHT_MATRIX_SCHEMA is a dict."""
        self.assertIsInstance(WEIGHT_MATRIX_SCHEMA, dict)

    def test_schema_has_type_and_properties(self):
        """WEIGHT_MATRIX_SCHEMA has 'type' and 'properties'."""
        self.assertIn("type", WEIGHT_MATRIX_SCHEMA)
        self.assertIn("properties", WEIGHT_MATRIX_SCHEMA)


class TestWeightMatrixDataclass(unittest.TestCase):
    def test_default_schema_version(self):
        """WeightMatrix default schema_version is '1.0'."""
        m = WeightMatrix()
        self.assertEqual(m.schema_version, "1.0")

    def test_default_verdict(self):
        """WeightMatrix default verdict is 'PENDING'."""
        m = WeightMatrix()
        self.assertEqual(m.verdict, "PENDING")


if __name__ == "__main__":
    unittest.main()