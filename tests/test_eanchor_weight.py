#!/usr/bin/env python3
"""tests/test_eanchor_weight.py — L2: WeightMatrix, compute_weights."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from eanchor_weight import compute_weights, WeightMatrix, clamp
from eanchor_heuristic import HeuristicBundle, HeuristicResult


def bundle(**verdicts):
    results = {}
    for hid, v in verdicts.items():
        results[hid] = HeuristicResult(heuristic_id=hid, verdict=v[0], weight=v[1])
    return HeuristicBundle(concept_id="c1", verdicts=results, confidence=0.5)


class TestComputeWeights:
    def test_empty_bundle(self):
        b = HeuristicBundle("c1", {}, 0.0)
        wm = compute_weights(b)
        assert isinstance(wm, WeightMatrix)
        assert wm.verdict == "PENDING"

    def test_all_verbose(self):
        b = bundle(E14=("NOT_OVERKILL", 0.7), E16=("OK", 0.6), E17=("OK", 0.6), E18=("NOT_REDUNDANT", 0.5))
        wm = compute_weights(b)
        assert isinstance(wm, WeightMatrix)
        assert wm.branches["A_taxonomy"] > 0.3
        assert wm.verdict in ("ADOPT", "ADAPT", "DEFER")

    def test_overkill_branch_A_low(self):
        b = bundle(E14=("OVERKILL", 0.3))
        wm = compute_weights(b)
        assert wm.branches["A_taxonomy"] < 0.4

    def test_branch_B_architecture(self):
        b = bundle(E18=("NOT_REDUNDANT", 0.6))
        wm = compute_weights(b)
        assert wm.branches["B_architecture"] > 0.0

    def test_branch_C_research(self):
        b = bundle(E16=("OK", 0.7), E17=("OK", 0.7))
        wm = compute_weights(b)
        assert wm.branches["C_research"] > 0.0

    def test_clamp_bounds(self):
        assert clamp(0.5) == 0.5
        assert clamp(-1.0) == 0.0
        assert clamp(2.0) == 1.0

    def test_schema_version(self):
        wm = WeightMatrix()
        assert wm.schema_version == "1.0"

    def test_confidence_passthrough(self):
        b = HeuristicBundle("c1", {}, 0.87)
        wm = compute_weights(b)
        assert wm.confidence == 0.87