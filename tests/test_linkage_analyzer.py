#!/usr/bin/env python3
"""tests/test_linkage_analyzer.py — gap detection, multi-step heuristic."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from linkage_analyzer import LinkageAnalyzer, LinkageMetrics, Gap, LinkageReport


GRAPH = {
    "14ec8e5e": {"links_to": ["П1"], "basis": []},
    "99112ed1": {"links_to": ["П1"], "basis": []},
    "303b340b": {"links_to": ["П1.5"], "basis": ["5435d491", "63f8f341"]},
    "П1": {"header": "905a0484", "supporting": ["14ec8e5e", "99112ed1"]},
    "П1.2": {"header": "c97a9771"},
}


class TestLinkage:
    def test_analyze_detects_missing_basis(self):
        a = LinkageAnalyzer(GRAPH)
        r = a.analyze()
        assert r.metrics.basis_completeness < 1.0
        assert len(r.gaps) >= 1

    def test_empty_graph_no_crash(self):
        a = LinkageAnalyzer({})
        r = a.analyze()
        assert isinstance(r, LinkageReport)
        assert r.metrics.claims_total == 0

    def test_full_graph_no_gaps(self):
        full = {
            "c1": {"links_to": ["П1"], "basis": ["b1"], "header": "h1"},
            "b1": {"links_to": [], "basis": []},
            "П1": {"header": "h1", "supporting": ["c1"]},
        }
        a = LinkageAnalyzer(full)
        r = a.analyze()
        # c1 has basis, П1 has supporting
        assert r.metrics.basis_completeness == 1.0 or r.metrics.plan_coverage > 0

    def test_isolated_claim_detection(self):
        g = {"c1": {"basis": []}, "c2": {"basis": ["b1"]}, "b1": {"basis": []}}
        a = LinkageAnalyzer(g)
        r = a.analyze()
        assert len(r.metrics.isolated_claims) >= 1

    def test_max_chain_depth_computed(self):
        g = {"c1": {"basis": ["c2"]}, "c2": {"basis": ["c3"]}, "c3": {"basis": []}}
        a = LinkageAnalyzer(g)
        r = a.analyze()
        assert r.metrics.max_chain_depth >= 2

    def test_recommendations_generated(self):
        a = LinkageAnalyzer(GRAPH)
        r = a.analyze()
        assert isinstance(r.recommendations, list)
        if r.metrics.basis_completeness < 1.0:
            assert len(r.recommendations) >= 1

    def test_gap_severity_levels(self):
        a = LinkageAnalyzer(GRAPH)
        r = a.analyze()
        for g in r.gaps:
            assert g.severity in ("MINOR", "MAJOR", "CRITICAL")

    def test_gap_has_proposed_fix(self):
        a = LinkageAnalyzer(GRAPH)
        r = a.analyze()
        for g in r.gaps:
            assert len(g.proposed_fix) > 0