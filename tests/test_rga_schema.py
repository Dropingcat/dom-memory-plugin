#!/usr/bin/env python3
"""tests/test_rga_schema.py — fixed: Tier is str-subclass, not Enum."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from rga_schema import RGA, Grain, Question, Answer, RGADecision, Edge, EdgeType, GraphMetrics, Tier, classify_value, get_profile


class TestRgaSchema:
    def test_tier_classification_hook_is_T1(self):
        # plan_hook: crit=0.9 (hook), freq=0.5, irrev=0.8, strat=0.5 → 0.63 → T1
        tier, score = classify_value("opencode/hooks/plan_hook.py", "hook", 5000)
        assert tier == Tier.T1
        assert 0.6 <= score < 0.8

    def test_tier_classification_script_is_T3(self):
        tier, score = classify_value("scripts/crosscheck_pylint.py", "script", 10)
        assert tier == Tier.T3

    def test_tier_classification_concept_adr_is_T4(self):
        tier, score = classify_value("docs/DORC_ADR.md", "concept", 0)
        assert tier == Tier.T4

    def test_profile_T1_gates(self):
        prof = get_profile(Tier.T1)
        assert prof["why_depth"] == 3
        assert "w" in prof["gates"]

    def test_profile_T3_minimal(self):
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
        g.decisions.append(RGADecision(decision_id="D1", decision="ADOPT", grain_id="G1"))
        g.edges.append(Edge(source_id="Q1", target_id="G1", edge_type=EdgeType.GENERATES))
        m = g.metrics()
        assert m.total_nodes > 0

    def test_edge_types(self):
        assert EdgeType.GENERATES.value == "generates"
        assert EdgeType.REFUTES.value == "refutes"
        assert EdgeType.REINFORCES.value == "reinforces"

    def test_tier_is_str_subclass(self):
        assert Tier.T0 == "T0"
        assert isinstance(Tier.T1, str)

    def test_clamp_imported_from_rga_if_available(self):
        try:
            from rga_schema import clamp
            assert clamp(0.5) == 0.5
        except ImportError:
            pass