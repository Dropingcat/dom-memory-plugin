#!/usr/bin/env python3
"""tests/test_eanchor_heuristic.py — L1: E14-E20 heuristics."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from eanchor_heuristic import run_heuristics, HeuristicBundle, HeuristicResult, HEURISTIC_REGISTRY


def concept(text, **kw):
    return {"claim_text": text, "concept_id": "c1", "name": "test", **kw}


class TestHeuristicsRun:
    def test_runs_phase1_heuristics(self):
        bundle = run_heuristics(concept("Implement AI for weather prediction"))
        assert isinstance(bundle, HeuristicBundle)
        for hid in ("E14", "E16", "E17", "E18"):
            assert hid in bundle.verdicts, f"Missing {hid}"

    def test_confidence_in_range(self):
        bundle = run_heuristics(concept("Small enhancement"))
        assert 0.0 <= bundle.confidence <= 1.0

    def test_each_result_has_required_fields(self):
        bundle = run_heuristics(concept("Rewrite entire pipeline"))
        for hid, r in bundle.verdicts.items():
            assert isinstance(r, HeuristicResult)
            assert r.heuristic_id == hid
            assert 0.0 <= r.weight <= 1.0

    def test_short_claim_not_overkill(self):
        bundle = run_heuristics(concept("Small fix"))
        assert bundle.verdicts["E14"].verdict == "NOT_OVERKILL"

    def test_long_claim_is_overkill(self):
        bundle = run_heuristics(concept("X" * 300))
        assert bundle.verdicts["E14"].verdict == "OVERKILL"

    def test_empty_claim_does_not_crash(self):
        bundle = run_heuristics(concept(""))
        assert isinstance(bundle, HeuristicBundle)

    def test_e15_registered_but_not_in_pipeline(self):
        assert "E15" in HEURISTIC_REGISTRY
        bundle = run_heuristics(concept("Test"))
        assert "E15" not in bundle.verdicts  # known gap: not in PHASE_1

    def test_e15_direct_call_with_boundaries(self):
        from eanchor_heuristic import _heuristic_e15
        r = _heuristic_e15(concept("Idea", boundaries=["scope", "limits"]))
        assert r.verdict == "NOT_OVERKILL"
        assert r.sources_cited == 2

    def test_e16_with_defined_terms(self):
        bundle = run_heuristics(concept("Concept", defined_terms=["term1", "term2"]))
        assert bundle.verdicts["E16"].verdict == "NOT_OVERKILL"

    def test_e16_without_defined_terms(self):
        bundle = run_heuristics(concept("Vague concept"))
        assert bundle.verdicts["E16"].verdict == "OVERKILL"

    def test_blind_spots_collected(self):
        bundle = run_heuristics(concept("Vague concept"))
        assert isinstance(bundle.blind_spots, list)

    def test_e19_fires_on_overkill(self):
        bundle = run_heuristics(concept("X" * 300))
        assert "E19" in bundle.verdicts

    def test_e19_skipped_on_not_overkill(self):
        bundle = run_heuristics(concept("Small fix"))
        assert "E19" not in bundle.verdicts

    def test_e20_synthesizes(self):
        bundle = run_heuristics(concept("Test concept"))
        assert "E20" in bundle.verdicts

    def test_registry_has_all_seven(self):
        for hid in ("E14", "E15", "E16", "E17", "E18", "E19", "E20"):
            assert hid in HEURISTIC_REGISTRY

    def test_e17_assumptions_list(self):
        bundle = run_heuristics(concept("Concept", assumptions=["it works"]))
        assert "E17" in bundle.verdicts

    def test_e18_overlap_score(self):
        bundle = run_heuristics(concept("Concept", overlap_score=0.8))
        assert "E18" in bundle.verdicts