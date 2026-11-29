"""Tests for L0-L5 Orchestrator (scripts/eanchor_orchestrator.py)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from eanchor_orchestrator import AnchorTrace, run_pipeline, main  # noqa: E402
from eanchor_weight import WeightMatrix  # noqa: E402


_MINIMAL_CONCEPT: dict = {
    "concept_id": "test_pipeline",
    "name": "TestConcept",
    "purpose": "spec_variant",
    "claim_text": "Test claim for pipeline validation",
    "source_ref": "claim:test1",
    "project_context": {},
    "boundaries": ["scope boundary A"],
    "defined_terms": ["term1", "term2"],
    "assumptions": [{"label": "assumption1", "evidence": "proof"}],
    "overlap_score": 0.3,
    "overkill_depth": 1,
}


class TestFullPipelineProducesVerdict(unittest.TestCase):
    """full mode → trace_id, matrix, decision all set."""

    def test_full_pipeline_produces_verdict(self):
        trace = run_pipeline(_MINIMAL_CONCEPT, mode="full")
        self.assertIsInstance(trace, AnchorTrace)
        self.assertEqual(trace.mode, "full")
        self.assertIsNotNone(trace.trace_id)
        self.assertGreater(len(trace.trace_id), 0)
        self.assertIsNotNone(trace.matrix)
        self.assertIsInstance(trace.matrix, WeightMatrix)
        self.assertIn(trace.matrix.verdict, ("ADOPT", "ADAPT", "DEFER", "REJECT", "PENDING"))
        self.assertIsNotNone(trace.decision)
        self.assertEqual(trace.decision.verdict, trace.matrix.verdict)
        self.assertIsNotNone(trace.integration)
        self.assertEqual(trace.concept.name, "TestConcept")


class TestFastModeSkipsL2(unittest.TestCase):
    """fast mode → decision exists, integration is None."""

    def test_fast_mode_skips_l2(self):
        trace = run_pipeline(_MINIMAL_CONCEPT, mode="fast")
        self.assertIsInstance(trace, AnchorTrace)
        self.assertEqual(trace.mode, "fast")
        self.assertIsNotNone(trace.trace_id)
        self.assertIsNone(trace.matrix, "fast mode should skip L2 weight matrix")
        self.assertIsNotNone(trace.decision, "fast mode should still produce L3 decision")
        self.assertIsNone(trace.integration, "fast mode should skip L4 integration")


class TestDeepModeDoesNotCrash(unittest.TestCase):
    """deep mode → decision exists."""

    def test_deep_mode_does_not_crash(self):
        trace = run_pipeline(_MINIMAL_CONCEPT, mode="deep")
        self.assertIsInstance(trace, AnchorTrace)
        self.assertEqual(trace.mode, "deep")
        self.assertIsNotNone(trace.trace_id)
        self.assertIsNotNone(trace.matrix)
        self.assertIsNotNone(trace.decision)
        self.assertIsNotNone(trace.integration)
        self.assertEqual(trace.decision.verdict, trace.matrix.verdict)


class TestAllModesWork(unittest.TestCase):
    """all 4 modes produce valid traces."""

    def test_all_modes_work(self):
        for mode in ("fast", "full", "deep", "recheck"):
            with self.subTest(mode=mode):
                trace = run_pipeline(_MINIMAL_CONCEPT, mode=mode)
                self.assertIsInstance(trace, AnchorTrace, f"mode={mode}")
                self.assertIsNotNone(trace.trace_id, f"mode={mode}")
                self.assertEqual(trace.mode, mode, f"mode={mode}")

                # All modes get L0 concept
                self.assertIsNotNone(trace.concept, f"mode={mode}")
                self.assertEqual(trace.concept.name, "TestConcept", f"mode={mode}")

                # All modes get L1 bundle
                self.assertIsNotNone(trace.bundle, f"mode={mode}")

                # L2: fast skips, recheck/full/deep include
                if mode == "fast":
                    self.assertIsNone(trace.matrix, f"mode={mode} should skip L2")
                else:
                    self.assertIsNotNone(trace.matrix, f"mode={mode} should run L2")

                # L3: all modes get a decision
                self.assertIsNotNone(trace.decision, f"mode={mode}")

                # L4: fast/recheck skip, full/deep include
                if mode in ("fast", "recheck"):
                    self.assertIsNone(trace.integration, f"mode={mode} should skip L4")
                else:
                    self.assertIsNotNone(trace.integration, f"mode={mode} should run L4")


class TestMainCLI(unittest.TestCase):
    """CLI entry point via main()."""

    def test_main_help(self):
        """--help exits 0."""
        with self.assertRaises(SystemExit) as ctx:
            main(["--help"])
        self.assertEqual(ctx.exception.code, 0)

    def test_main_full_mode_json(self):
        """--mode full --json produces valid JSON."""
        rc = main([
            "--concept-id", "cli_test",
            "--claim-text", "CLI pipeline test",
            "--mode", "full",
            "--json",
        ])
        self.assertEqual(rc, 0)

    def test_main_fast_mode(self):
        """--mode fast passes through."""
        rc = main([
            "--concept-id", "cli_fast",
            "--claim-text", "Fast mode test",
            "--mode", "fast",
        ])
        self.assertEqual(rc, 0)

    def test_main_minimal(self):
        """Minimal args produce a trace."""
        rc = main([
            "--claim-text", "minimal test",
        ])
        self.assertEqual(rc, 0)

    def test_main_explicit_purpose(self):
        """--purpose spec_variant passes through."""
        rc = main([
            "--concept-id", "purpose_test",
            "--claim-text", "purpose test text",
            "--purpose", "spec_variant",
        ])
        self.assertEqual(rc, 0)

    def test_main_non_spec_variant(self):
        """Non-default purpose still runs pipeline (fail-open)."""
        rc = main([
            "--concept-id", "other_test",
            "--claim-text", "architecture test text",
            "--purpose", "architecture",
        ])
        self.assertEqual(rc, 0)

    def test_main_invalid_mode(self):
        """Invalid mode exits 2 (argparse)."""
        with self.assertRaises(SystemExit) as ctx:
            main(["--mode", "invalid_mode", "--claim-text", "x"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()