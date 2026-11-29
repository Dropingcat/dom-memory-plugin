"""Tests for HeuristicExecutor with YAML-backed contracts."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from heuristic_executor import (
    HeuristicRegistry,
    HeuristicExecutor,
    HeuristicVerdict,
    run_heuristic,
    DEFAULT_CONFIG_PATH,
)


class TestHeuristicRegistry(unittest.TestCase):
    """YAML config loading."""

    def test_config_exists(self):
        self.assertTrue(DEFAULT_CONFIG_PATH.exists(), f"Config not found: {DEFAULT_CONFIG_PATH}")

    def test_registry_loads_all_heuristics(self):
        reg = HeuristicRegistry(DEFAULT_CONFIG_PATH)
        self.assertGreaterEqual(reg.count, 7, f"Expected >=7 heuristics, got {reg.count}")
        for hid in ("E14", "E15", "E16", "E17", "E18", "E19", "E20"):
            self.assertIsNotNone(reg.get(hid), f"{hid} not in registry")

    def test_registry_has_version(self):
        reg = HeuristicRegistry(DEFAULT_CONFIG_PATH)
        self.assertRegex(reg.version, r"\d+\.\d+")

    def test_registry_has_weight_matrix(self):
        reg = HeuristicRegistry(DEFAULT_CONFIG_PATH)
        self.assertIn("branches", reg.weight_matrix)
        self.assertIn("verdicts", reg.weight_matrix)


class TestE14Overkill(unittest.TestCase):
    """E14: Overkill Check."""

    def setUp(self):
        self.ex = HeuristicExecutor(HeuristicRegistry(DEFAULT_CONFIG_PATH))

    def test_small_context_not_overkill(self):
        v = self.ex.run_e14(claim_text="short", context_size=10, project_scale=10)
        self.assertEqual(v.heuristic_id, "E14")
        self.assertIn(v.verdict, ("NOT_OVERKILL", "UNCERTAIN"))
        self.assertGreaterEqual(v.weight, 0.0)
        self.assertLessEqual(v.weight, 1.0)

    def test_large_context_overkill(self):
        v = self.ex.run_e14(claim_text="x" * 300, context_size=500, project_scale=2)
        self.assertEqual(v.verdict, "OVERKILL")
        self.assertGreaterEqual(v.weight, 0.8)

    def test_fail_open_unknown_id(self):
        v = self.ex.run("E99")
        self.assertEqual(v.verdict, "UNSUPPORTED")
        self.assertEqual(v.weight, 0.0)


class TestE15Integration(unittest.TestCase):
    """E15: Integration Check."""

    def setUp(self):
        self.ex = HeuristicExecutor(HeuristicRegistry(DEFAULT_CONFIG_PATH))

    def test_known_component_conflict(self):
        v = self.ex.run_e15(component="Factory MCP", existing_stack=["Factory MCP", "DOM"])
        self.assertEqual(v.verdict, "CONFLICT")

    def test_new_component_with_boundaries_ok(self):
        v = self.ex.run_e15(component="OTel", existing_stack=["DOM"], boundaries=["logging", "metrics"])
        self.assertEqual(v.verdict, "OK")

    def test_no_boundaries_uncertain(self):
        v = self.ex.run_e15(component="OTel", existing_stack=["DOM"], boundaries=[])
        self.assertEqual(v.verdict, "UNCERTAIN")


class TestE16Provenance(unittest.TestCase):
    """E16: Provenance Check."""

    def setUp(self):
        self.ex = HeuristicExecutor(HeuristicRegistry(DEFAULT_CONFIG_PATH))

    def test_no_terms_overkill(self):
        v = self.ex.run_e16(defined_terms=[])
        self.assertEqual(v.verdict, "OVERKILL")

    def test_sufficient_terms_ok(self):
        v = self.ex.run_e16(defined_terms=["term1", "term2", "term3"])
        self.assertEqual(v.verdict, "OK")


class TestE17Assumptions(unittest.TestCase):
    """E17: Assumption Validation."""

    def setUp(self):
        self.ex = HeuristicExecutor(HeuristicRegistry(DEFAULT_CONFIG_PATH))

    def test_all_supported_ok(self):
        v = self.ex.run_e17(assumptions=[{"text": "A", "evidence": "src1"}, {"text": "B", "evidence": "src2"}])
        self.assertEqual(v.verdict, "OK")

    def test_unsupported_overkill(self):
        v = self.ex.run_e17(assumptions=[{"text": "A", "evidence": ""}])
        self.assertEqual(v.verdict, "OVERKILL")

    def test_no_assumptions_overkill(self):
        v = self.ex.run_e17(assumptions=[])
        self.assertEqual(v.verdict, "OVERKILL")


class TestE18Redundancy(unittest.TestCase):
    """E18: Redundancy Check."""

    def setUp(self):
        self.ex = HeuristicExecutor(HeuristicRegistry(DEFAULT_CONFIG_PATH))

    def test_high_overlap_redundant(self):
        v = self.ex.run_e18(overlap_score=0.9)
        self.assertEqual(v.verdict, "REDUNDANT")

    def test_low_overlap_not_redundant(self):
        v = self.ex.run_e18(overlap_score=0.1)
        self.assertEqual(v.verdict, "NOT_REDUNDANT")


class TestE19Counterfactual(unittest.TestCase):
    """E19: Counterfactual."""

    def setUp(self):
        self.ex = HeuristicExecutor(HeuristicRegistry(DEFAULT_CONFIG_PATH))

    def test_deep_overkill(self):
        v = self.ex.run_e19(claim_text="test", overkill_depth=5)
        self.assertEqual(v.verdict, "DEEP_OVERKILL")

    def test_shallow_possible(self):
        v = self.ex.run_e19(claim_text="test", overkill_depth=0)
        self.assertEqual(v.verdict, "POSSIBLE")


class TestE20Synthesis(unittest.TestCase):
    """E20: Synthesis."""

    def setUp(self):
        self.ex = HeuristicExecutor(HeuristicRegistry(DEFAULT_CONFIG_PATH))

    def test_always_uncertain(self):
        v = self.ex.run_e20(verdicts={})
        self.assertEqual(v.verdict, "UNCERTAIN")


class TestHeuristicVerdict(unittest.TestCase):
    """Verdict structure."""

    def test_all_weights_in_range(self):
        ex = HeuristicExecutor(HeuristicRegistry(DEFAULT_CONFIG_PATH))
        for hid in ("E14", "E15", "E16", "E17", "E18", "E19", "E20"):
            v = ex.run(hid)
            self.assertGreaterEqual(v.weight, 0.0, f"{hid} weight < 0")
            self.assertLessEqual(v.weight, 1.0, f"{hid} weight > 1")
            self.assertEqual(v.heuristic_version, "1.0")

    def test_make_trace_data(self):
        from heuristic_executor import make_trace_claim_data
        v = HeuristicVerdict(heuristic_id="E14", heuristic_version="1.0", verdict="OVERKILL", weight=0.9)
        data = make_trace_claim_data(v, concept_id="c1")
        self.assertEqual(data["heuristic_id"], "E14")
        self.assertEqual(data["verdict"], "OVERKILL")
        self.assertEqual(data["concept_id"], "c1")


class TestRunHeuristicFast(unittest.TestCase):
    """Global fast-path."""

    def test_run_heuristic_e14(self):
        v = run_heuristic("E14", claim_text="test", context_size=100, project_scale=10)
        self.assertEqual(v.heuristic_id, "E14")
        self.assertIn(v.verdict, ("NOT_OVERKILL", "OVERKILL", "UNCERTAIN"))


if __name__ == "__main__":
    unittest.main()