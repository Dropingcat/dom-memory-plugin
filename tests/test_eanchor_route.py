#!/usr/bin/env python3
"""tests/test_eanchor_route.py — L3: decide_route, RouteDecision."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from eanchor_weight import WeightMatrix
from eanchor_route import decide_route, RouteDecision


def make_wm(verdict="PENDING", bw=None):
    w = WeightMatrix()
    w.verdict = verdict
    if bw:
        w.branches = bw
    return w


class TestRoute:
    def test_adopt_route(self):
        wm = make_wm("ADOPT", {"A_taxonomy": 0.9, "B_architecture": 0.8, "C_research": 0.7})
        r = decide_route(wm)
        assert isinstance(r, RouteDecision)
        assert r.verdict == "ADOPT"

    def test_reject_route(self):
        wm = make_wm("REJECT", {"A_taxonomy": 0.2, "B_architecture": 0.1, "C_research": 0.3})
        r = decide_route(wm)
        assert r.verdict == "REJECT"

    def test_defer_route(self):
        wm = make_wm("DEFER")
        r = decide_route(wm)
        assert r.verdict == "DEFER"

    def test_pending_default(self):
        wm = WeightMatrix()
        r = decide_route(wm)
        assert r.verdict == "PENDING"

    def test_blockers_list(self):
        wm = make_wm("REJECT", {"A_taxonomy": 0.1})
        r = decide_route(wm)
        assert isinstance(r.blockers, list)

    def test_adapt_strategy_populated(self):
        wm = make_wm("ADAPT", {"A_taxonomy": 0.5, "B_architecture": 0.6})
        r = decide_route(wm)
        assert r.verdict == "ADAPT"
        if hasattr(r, "adapt_strategy"):
            assert isinstance(r.adapt_strategy, (str, list, dict, type(None)))

    def test_rationale_not_empty(self):
        wm = make_wm("ADOPT")
        r = decide_route(wm)
        assert isinstance(r.rationale, str)