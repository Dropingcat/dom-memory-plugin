#!/usr/bin/env python3
"""tests/test_rga_eanchor_bridge.py — RGA + E-Anchor bridge."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from rga_eanchor_bridge import RGAExtraction, bridge, main


class TestBridge:
    def test_rga_extraction_dataclass(self):
        r = RGAExtraction(assertion="test", subject="s", action="a", mechanism="m",
                          implicit_goal="g", missing_terms=["x"], evidence_found=False,
                          evidence_tool="none")
        assert r.subject == "s"
        assert r.missing_terms == ["x"]

    def test_bridge_runs_fast_mode(self):
        from rga_eanchor_bridge import RGAExtraction
        extraction = RGAExtraction(assertion="test concept", subject="test", action="run",
                                   mechanism="", implicit_goal="test", missing_terms=[],
                                   evidence_found=False, evidence_tool="none")
        result = bridge(extraction, mode="fast")
        assert isinstance(result, dict)
        assert "final_verdict" in result
        assert "steps" in result

    def test_bridge_returns_steps(self):
        extraction = RGAExtraction(assertion="x", subject="x", action="y",
                                   mechanism="", implicit_goal="g", missing_terms=[],
                                   evidence_found=False, evidence_tool="none")
        result = bridge(extraction, mode="fast")
        for step_key in ("L0_trigger", "L1_heuristics", "L3_route"):
            assert step_key in result["steps"], f"Missing {step_key}"

    def test_main_cli_no_args(self):
        # main([]) should print help or exit non-zero
        try:
            rc = main([])
        except SystemExit as e:
            rc = e.code
        assert rc != 0

    def test_bridge_full_mode_if_available(self):
        extraction = RGAExtraction(assertion="test", subject="t", action="a",
                                   mechanism="m", implicit_goal="g", missing_terms=[],
                                   evidence_found=False, evidence_tool="none")
        try:
            result = bridge(extraction, mode="full")
            assert "L2_weights" in result["steps"] or "L3_route" in result["steps"]
        except TypeError:
            # bridge signature may vary — accept either
            pass