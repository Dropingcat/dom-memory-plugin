"""Tests for L5 Deep Provenance Audit (scripts/eanchor_audit.py)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from eanchor_audit import audit_pipeline, audit_term_selection, audit_question_selection, audit_cycle  # noqa: E402
from eanchor_heuristic import HeuristicResult  # noqa: E402


class TestTermSelectionAudit(unittest.TestCase):
    """Почему выбраны именно эти слова."""

    def test_subject_extracted_from_assertion(self):
        extraction = {
            "assertion": "Integrate Arize Phoenix PXI for LLM tracing",
            "subject": "Arize Phoenix PXI",
            "action": "integrate",
            "mechanism": "tracing",
            "goal": "LLM observability",
        }
        terms = audit_term_selection(extraction)
        subjects = [t for t in terms if t.source_context == "subject"]
        self.assertEqual(len(subjects), 1)
        self.assertEqual(subjects[0].term, "Arize Phoenix PXI")
        self.assertIn("why_selected", subjects[0].__dict__)
        self.assertGreater(len(subjects[0].rejected_alternatives), 0)

    def test_alternatives_found(self):
        extraction = {
            "assertion": "Use OTel SDK for distributed tracing in Python microservices",
            "subject": "OTel SDK",
            "action": "use",
            "mechanism": "",
            "goal": "",
        }
        terms = audit_term_selection(extraction)
        if terms:
            self.assertGreater(len(terms[0].rejected_alternatives), 0)


class TestQuestionSelectionAudit(unittest.TestCase):
    """Почему заданы эти вопросы."""

    def test_always_heuristics_have_rationale(self):
        verdicts = {
            "E14": HeuristicResult("E14", "NOT_OVERKILL", 0.30),
            "E16": HeuristicResult("E16", "OK", 0.40),
            "E17": HeuristicResult("E17", "OK", 0.35),
            "E20": HeuristicResult("E20", "UNCERTAIN", 0.50),
        }
        questions = audit_question_selection(verdicts, 0.5)
        for q in questions:
            self.assertNotEqual(q.why_this_question, "unknown",
                                f"{q.heuristic_id} has no selection rationale")
            self.assertGreaterEqual(q.answer_quality, 0.0)
            self.assertLessEqual(q.answer_quality, 1.0)

    def test_e19_conditional_on_e14(self):
        verdicts_with_e19 = {
            "E14": HeuristicResult("E14", "OVERKILL", 0.9),
            "E19": HeuristicResult("E19", "OVERKILL", 0.95),
            "E20": HeuristicResult("E20", "UNCERTAIN", 0.5),
        }
        questions = audit_question_selection(verdicts_with_e19, 0.8)
        q19 = [q for q in questions if q.heuristic_id == "E19"]
        self.assertEqual(len(q19), 1)
        self.assertEqual(q19[0].parent_question, "E14")


class TestCycleAudit(unittest.TestCase):
    """Почему именно столько итераций."""

    def test_convergence_stop(self):
        cycle = audit_cycle(
            iteration_history=[{"convergence": 0.5, "quality": 0.4},
                               {"convergence": 0.8, "quality": 0.7},
                               {"convergence": 0.95, "quality": 0.9}],
            max_cycles=5,
        )
        self.assertIn("convergence", cycle.why_stopped.lower())
        self.assertEqual(cycle.total_iterations, 3)
        self.assertEqual(cycle.max_allowed, 5)

    def test_max_cycles_stop(self):
        cycle = audit_cycle(
            iteration_history=[{"convergence": 0.3}] * 5,
            max_cycles=5,
        )
        self.assertIn("max_iterations", cycle.why_stopped.lower())
        self.assertEqual(cycle.total_iterations, 5)


class TestAuditPipeline(unittest.TestCase):
    """Полный pipeline audit."""

    def test_full_pipeline_returns_all_sections(self):
        result = audit_pipeline(
            extraction={
                "assertion": "Test concept for E-Anchor",
                "subject": "TestConcept",
                "action": "implement",
                "mechanism": "pipeline",
                "goal": "automation",
            },
            bundle_verdicts={
                "E14": HeuristicResult("E14", "NOT_OVERKILL", 0.3),
                "E16": HeuristicResult("E16", "OK", 0.4),
            },
            bundle_confidence=0.6,
            route_decision={"verdict": "ADOPT"},
            cycle_history=[{"convergence": 0.7, "quality": 0.6}],
            max_cycles=5,
        )
        self.assertIn("provenance", result)
        self.assertIn("integrity", result)
        self.assertIn("gaps", result)
        self.assertIn("escalation_required", result)
        self.assertIn("terms", result["provenance"])
        self.assertIn("questions", result["provenance"])

    def test_pipeline_no_crash_on_empty(self):
        result = audit_pipeline()
        self.assertIn("integrity", result)
        self.assertEqual(len(result["gaps"]), 0)


if __name__ == "__main__":
    unittest.main()