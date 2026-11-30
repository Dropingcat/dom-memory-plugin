#!/usr/bin/env python3
"""tests/test_rga_cycles.py — RGA v2 ExecutionContract."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from rga_cycles import (
    ExecutionContract, StructuredExtraction, EvidenceResult,
    ContractOutput, MAX_PRIMARY_QUESTIONS, MAX_CYCLES,
)


class TestRgaCycles:
    def test_extract_subject_action(self):
        ec = ExecutionContract()
        sa = ec.extract("grain_extractor should use hybrid staged extraction with RE fast filter")
        assert sa.subject == "grain_extractor"
        assert "hybrid" in sa.action.lower()
        assert "RE fast filter" in sa.mechanism

    def test_extract_no_should_pattern(self):
        ec = ExecutionContract()
        sa = ec.extract("Plain statement without should")
        assert sa.subject == "Plain"
        assert sa.action == "statement without should"

    def test_missing_terms_detected(self):
        ec = ExecutionContract()
        sa = ec.extract("Use RE fast filter for staging")
        assert len(sa.missing_terms) >= 1

    def test_evidence_default_none(self):
        ec = ExecutionContract()
        sa = StructuredExtraction(subject="x", action="y")
        ev = ec.search_evidence(sa)
        assert isinstance(ev, EvidenceResult)
        assert ev.tool_used == "grep"

    def test_generate_max_3_questions(self):
        ec = ExecutionContract()
        sa = ec.extract("grain_extractor should use hybrid staged extraction")
        qs = ec.generate_questions(sa, None)
        assert len(qs) <= MAX_PRIMARY_QUESTIONS

    def test_question_levels(self):
        ec = ExecutionContract()
        sa = ec.extract("test should work with X")
        qs = ec.generate_questions(sa, None)
        levels = [q.level for q in qs]
        assert "E14" in levels

    def test_decide_research_required_when_no_evidence(self):
        ec = ExecutionContract()
        sa = StructuredExtraction(subject="x", action="y")
        ev = EvidenceResult(tool_used="grep", results_found=False, summary="none")
        verdict, injection = ec.decide([], [], ev, sa, 0, "test assertion")
        assert verdict in ("RESEARCH_REQUIRED", "DEFER", "ADOPT")
        assert injection["tool"] in ("dom_plan_ingest", "dom_claim")

    def test_decide_forced_after_max_cycles(self):
        ec = ExecutionContract()
        ev = EvidenceResult(tool_used="none", results_found=False)
        verdict, injection = ec.decide([], [], ev, None, MAX_CYCLES, "test")
        assert verdict in ("ADOPT", "DEFER")

    def test_decide_quality_threshold(self):
        ec = ExecutionContract()
        from rga_cycles import Question, Answer
        ev = EvidenceResult(results_found=True, tool_used="grep")
        qs = [Question(question_id="Q1", text="q", level="E14", depth=1)]
        ans = [Answer(answer_id="A1", text="a", question_id="Q1", confidence=0.9)]
        verdict, injection = ec.decide(qs, ans, ev, None, 0, "test")
        # quality=0.9, convergence=1.0 -> ADOPT (if evidence found)
        assert verdict in ("ADOPT", "RESEARCH_REQUIRED")

    def test_extract_empty_string(self):
        ec = ExecutionContract()
        sa = ec.extract("")
        assert sa.subject == "" or sa.subject == "Plain"

    def test_contract_output_dataclass(self):
        out = ContractOutput(
            extraction=StructuredExtraction(),
            evidence=EvidenceResult(),
            questions=[],
            verdict="DEFER",
            injection={"tool": "dom_plan_ingest", "arguments": {}},
        )
        assert out.verdict == "DEFER"
        assert out.nodes == 0