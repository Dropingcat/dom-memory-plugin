#!/usr/bin/env python3
"""tests/test_rga_schema.py — RGA Graph(V,E,M,C), E21 Value-Tier."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from rga_schema import (
    RGA, Grain, Question, Answer, RGADecision, Edge, EdgeType,
    Verdict, GraphMetrics, Tier, classify_value, get_profile,
)


class TestRgaSchema:
    def test_tier_classification_critical_hook(self):
        tier, score = classify_value("opencode/hooks/plan_hook.py", "hook", 5000)
        assert tier == Tier.T0
        assert score >= 0.8

    def test_tier_classification_script(self):
        tier, score = classify_value("scripts/crosscheck_pylint.py", "script", 10)
        assert tier == Tier.T3

    def test_tier_classification_concept_adr(self):
        tier, score = classify_value("docs/DORC_ADR.md", "concept", 0)
        assert tier == Tier.T4

    def test_profile_t0_full_gates(self):
        prof = get_profile(Tier.T0)
        assert prof["why_depth"] == 4
        assert "auditor" in prof["gates"]

    def test_profile_t3_minimal(self):
        prof = get_profile(Tier.T3)
        assert prof["why_depth"] == 1
        assert prof["gates"] == ["w"]

    def test_rga_graph_empty_metrics(self):
        g = RGA()
        m = g.metrics()
        assert isinstance(m, GraphMetrics)
        assert m.convergence_rate == 0.0

    def test_rga_add_grain(self):
        g = RGA()
        g.grains.append(Grain(grain_id="G1", text="test", source="ai", grain_type="assertion"))
        assert len(g.grains) == 1

    def test_rga_build_full_cycle(self):
        g = RGA()
        g.grains.append(Grain(grain_id="G1", text="X", source="ai", grain_type="assertion"))
        g.questions.append(Question(question_id="Q1", text="why", level="E14", depth=1, status="closed"))
        g.answers.append(Answer(answer_id="A1", text="because", question_id="Q1", confidence=0.9))
        g.decisions.append(RGADecision(decision_id="D1", decision=Verdict.ADOPT, grain_id="G1"))
        g.edges.append(Edge(source_id="Q1", target_id="G1", edge_type=EdgeType.GENERATES))
        m = g.metrics()
        assert m.total_nodes > 0
        assert m.convergence_rate > 0

    def test_edge_types(self):
        assert EdgeType.GENERATES.value == "generates"
        assert EdgeType.REFUTES.value == "refutes"
        assert EdgeType.REINFORCES.value == "reinforces"
        assert EdgeType.DEPENDS_ON.value == "depends_on"
        assert EdgeType.CONTRADICTS.value == "contradicts"

    def test_verdict_enum(self):
        for v in ("ADOPT", "DEFER", "REJECT", "SIMPLIFY", "RESOLVE"):
            assert hasattr(Verdict, v)

    def test_tier_enum(self):
        for t in ("T0", "T1", "T2", "T3", "T4"):
            assert hasattr(Tier, t)

    def test_clamp_from_rga(self):
        # clamp is imported from rga_schema if not in eanchor_weight
        try:
            from rga_schema import clamp
            assert clamp(0.5) == 0.5
        except ImportError:
            pass