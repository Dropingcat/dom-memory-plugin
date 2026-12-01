#!/usr/bin/env python3
"""tests/test_proactive_analyzer.py"""
import sys, json; from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from proactive_analyzer import phase1_pattern, phase2_gap, phase3_compose, phase4_prioritize, analyze, ActionItem


CLAIMS = [
    {"claim_text": "grain_extractor should use hybrid staged extraction with RE fast filter", "name": "grain_extractor"},
    {"claim_text": "checkpoint_hook should use svc.system() to bypass gate", "name": "checkpoint_hook"},
    {"claim_text": "RGA integration with checkpoint_hook adds latency", "name": "rga_latency"},
]


class TestProactive:
    def test_phase1_returns_dict(self):
        p = phase1_pattern(CLAIMS)
        assert isinstance(p, dict)
        assert len(p) > 0

    def test_phase2_returns_gaps(self):
        g = phase2_gap(CLAIMS, catalog=["grain", "checkpoint"])
        assert isinstance(g, list)

    def test_phase3_composes(self):
        p = {"grain_extractor": 3, "checkpoint_hook": 2}
        g = ["grain_extractor", "checkpoint_hook"]
        items = phase3_compose(p, g)
        assert len(items) >= 1
        assert items[0].source == "compose"

    def test_phase4_ranks_top_n(self):
        items = [ActionItem("a", "r", 0, "gap"), ActionItem("b", "r", 0, "gap"),
                 ActionItem("c", "r", 0, "gap"), ActionItem("d", "r", 0, "gap"),
                 ActionItem("e", "r", 0, "gap"), ActionItem("f", "r", 0, "gap")]
        ranked = phase4_prioritize(items, top_n=3)
        assert len(ranked) == 3
        assert ranked[0].priority == 1

    def test_analyze_empty_returns_empty(self):
        assert analyze([], catalog=[]) == []

    def test_analyze_with_claims(self):
        items = analyze(CLAIMS, catalog=["grain", "checkpoint"], top_n=5)
        assert isinstance(items, list)

    def test_cli_no_args(self):
        from proactive_analyzer import main
        assert main([]) == 0

    def test_cli_json(self):
        from proactive_analyzer import main
        import tempfile, os
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(CLAIMS, f)
            tmp = f.name
        try:
            rc = main(["--claims-json", tmp, "--json"])
            assert rc == 0
        finally:
            os.unlink(tmp)