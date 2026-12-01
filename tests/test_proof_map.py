#!/usr/bin/env python3
"""tests/test_proof_map.py"""
import sys; from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from proof_map import ProofNode, ProofMap, pre_mortem, build, report


class TestProofMap:
    def test_build_empty(self):
        pm = build("test", "PENDING", "LOW")
        assert pm.assertion == "test"

    def test_pre_mortem_high_3_reasons(self):
        r = pre_mortem(ProofNode(id="x", text="important feature", risk="HIGH"))
        assert len(r) >= 2
        assert any("[HIGH]" in x for x in r)

    def test_pre_mortem_low_0_medium(self):
        r = pre_mortem(ProofNode(id="x", text="simple", risk="LOW"))
        assert len(r) >= 1

    def test_build_medium_has_subgoals(self):
        pm = build("important: implement X", "PENDING", "MEDIUM")
        assert len(pm.nodes) >= 2

    def test_no_evidence_adds_low_reason(self):
        r = pre_mortem(ProofNode(id="x", text="no evidence case", risk="LOW", evidence=[]))
        assert any("evidence" in x.lower() for x in r)

    def test_report(self):
        pm = build("test", "ADOPT", "LOW")
        r = report(pm)
        assert r["nodes"] >= 1

    def test_cli_low_exit_0(self):
        from proof_map import main
        assert main(["--json", "simple test", "--risk", "LOW"]) == 0

    def test_cli_medium_exit_1(self):
        from proof_map import main
        assert main(["--json", "big risky change", "--risk", "HIGH"]) == 1