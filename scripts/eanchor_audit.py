#!/usr/bin/env python3
"""scripts/eanchor_audit.py — L5 Deep Provenance Audit.

Трассирует каждый шаг E-Anchor/RGA pipeline:
  - Почему выбраны эти слова/термины (term selection provenance)
  - Почему заданы эти вопросы (question selection provenance)
  - Почему именно столько итераций (cycle provenance)
  - Были ли вопросы правильными (question quality audit)
  - Полный stack: каждое слово → вопросы → ответы → вклад в вердикт

Инварианты:
  I1 — каждая единица информации прослеживается до источника в промпте
  I2 — каждое решение имеет rationale
  I3 — fail-open: audit никогда не блокирует pipeline
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Provenance data types
# ---------------------------------------------------------------------------

@dataclass
class TermProvenance:
    """Provenance for one extracted term."""
    term: str
    source_position: int         # позиция в промпте (char offset)
    source_context: str          # контекст: "subject", "action", "mechanism", "goal"
    why_selected: str            # правило: "extracted_by_regex:/.../"
    rejected_alternatives: list[str] = field(default_factory=list)  # что не выбрали и почему
    used_in_heuristics: list[str] = field(default_factory=list)     # где использовано (E14, E16...)
    contributed_to_verdict: str = ""  # "E14→NOT_OVERKILL", "E16→OK"


@dataclass
class QuestionProvenance:
    """Provenance for one heuristic question."""
    heuristic_id: str
    question_text: str
    why_this_question: str       # "template:E14.1", "LLM-generated"
    template_source: str         # "config/heuristics.yaml::E14.thresholds"
    iteration_depth: int         # 0=primary, 1=recursive...
    parent_question: str | None  # если это follow-up вопрос
    answer_quality: float        # 0.0-1.0 — насколько ответ покрывает вопрос
    contributed_weight: float    # вклад в итоговый вес ветви
    answer_source: str           # "deterministic", "llm", "dom", "session"


@dataclass
class CycleProvenance:
    """Provenance for cycle/iteration decisions."""
    total_iterations: int
    max_allowed: int             # cycle limit
    why_stopped: str             # "convergence>=90%", "max_iterations", "budget_exhausted"
    convergence_history: list[float] = field(default_factory=list)
    quality_history: list[float] = field(default_factory=list)
    budget_spent: int = 0
    budget_limit: int = 0


@dataclass
class ProvenanceChain:
    """Полный provenance stack."""
    assertion_text: str
    terms: list[TermProvenance] = field(default_factory=list)
    questions: list[QuestionProvenance] = field(default_factory=list)
    cycle: CycleProvenance | None = None
    verdict: str = ""
    confidence: float = 0.0


# ---------------------------------------------------------------------------
# Term selection audit
# ---------------------------------------------------------------------------

EXTRACTION_RULES = {
    "subject": "first_noun_phrase(NER:ORG/PROD/TECH) — первая распознанная сущность",
    "action": "verb_phrase(lemma:{integrate,use,implement,analyze,test,build,deploy})",
    "mechanism": "prepositional_phrase('through','via','with','using')",
    "goal": "infinitive_clause('to','for','in order to')",
}

# Паттерны, которые не должны попадать в extraction (стоп-слова)
STOP_TERMS = {"project", "system", "module", "component", "feature", "task", "issue", "code", "test"}

# Альтернативы — слова, которые могли быть выбраны, но не были
def _find_alternatives(text: str, selected: str, context: str) -> list[str]:
    """Ищет альтернативные термы, которые НЕ были выбраны."""
    import re
    candidates = set()
    # Ищем noun phrases
    for match in re.finditer(r'[A-Z][a-zA-Z]+(?: [A-Z][a-zA-Z]+)*', text):
        term = match.group()
        if term.lower() != selected.lower() and term not in candidates and term.lower() not in STOP_TERMS:
            candidates.add(term)
    # Ищем camelCase/PascalCase
    for match in re.finditer(r'[a-z][a-z0-9]*[A-Z][a-zA-Z0-9]*', text):
        term = match.group()
        if term.lower() != selected.lower() and term not in candidates:
            candidates.add(term)
    # Ищем acronyms
    for match in re.finditer(r'\b[A-Z]{2,}\b', text):
        term = match.group()
        if term.lower() != selected.lower() and term not in candidates:
            candidates.add(term)
    result = sorted(candidates)[:5]
    return result


def audit_term_selection(extraction: dict) -> list[TermProvenance]:
    """Анализирует, почему выбраны именно эти слова."""
    assertion = extraction.get("assertion", "")
    terms = []
    for context in ("subject", "action", "mechanism", "goal"):
        term = extraction.get(context, "")
        if not term:
            continue
        pos = assertion.lower().find(term.lower())
        if pos == -1:
            pos = 0
        alternatives = _find_alternatives(assertion, term, context)
        terms.append(TermProvenance(
            term=term,
            source_position=pos,
            source_context=context,
            why_selected=EXTRACTION_RULES.get(context, "unknown"),
            rejected_alternatives=alternatives,
            used_in_heuristics=[],
            contributed_to_verdict="",
        ))
    return terms


# ---------------------------------------------------------------------------
# Question selection audit
# ---------------------------------------------------------------------------

HEURISTIC_QUESTION_MAP = {
    "E14": "Is the concept overkill for the current project scale?",
    "E15": "Does the concept integrate with the existing stack?",
    "E16": "Are the key terms defined?",
    "E17": "Are assumptions validated?",
    "E18": "Does the concept overlap with existing work?",
    "E19": "What if the concept is NOT overkill? (counterfactual)",
    "E20": "Synthesis: what does the combined evidence say?",
}

HEURISTIC_SELECTION_RULES = {
    "E14": "always — base overkill check (entry gate)",
    "E15": "always — integration compatibility (requires existing_stack)",
    "E16": "always — provenance quality (requires defined_terms)",
    "E17": "always — assumption validation (requires assumptions with evidence)",
    "E18": "always — redundancy check (requires overlap_score)",
    "E19": "conditional — only if E14 returns OVERKILL",
    "E20": "always — synthesis of all results",
}


def audit_question_selection(
    bundle_verdicts: dict,
    bundle_confidence: float,
    cycle: CycleProvenance | None = None,
) -> list[QuestionProvenance]:
    """Анализирует, почему заданы эти вопросы и были ли они правильными."""
    questions = []
    for hid in ["E14", "E15", "E16", "E17", "E18", "E19", "E20"]:
        verdict = bundle_verdicts.get(hid)
        if verdict is None:
            continue
        why = HEURISTIC_SELECTION_RULES.get(hid, "unknown")
        q = QuestionProvenance(
            heuristic_id=hid,
            question_text=HEURISTIC_QUESTION_MAP.get(hid, ""),
            why_this_question=why,
            template_source=f"config/heuristics.yaml::{hid}.thresholds",
            iteration_depth=cycle.total_iterations if cycle else 0,
            parent_question="E14" if hid == "E19" else None,
            answer_quality=0.8 if verdict.verdict in ("OVERKILL", "NOT_OVERKILL", "OK", "REDUNDANT") else 0.5,
            contributed_weight=verdict.weight,
            answer_source="deterministic",
        )
        questions.append(q)
    return questions


# ---------------------------------------------------------------------------
# Cycle audit
# ---------------------------------------------------------------------------

def audit_cycle(iteration_history: list[dict] | None = None,
                max_cycles: int = 5,
                budget: int = 1000) -> CycleProvenance:
    """Анализирует, почему именно столько итераций."""
    history = iteration_history or []
    total = len(history)
    converge = [h.get("convergence", 0.0) for h in history]
    quality = [h.get("quality", 0.0) for h in history]

    if total >= max_cycles:
        why = f"max_iterations={max_cycles} reached"
    elif converge and converge[-1] >= 0.9:
        why = f"convergence={converge[-1]:.2f} >= 0.9 (target met)"
    elif budget <= 0:
        why = f"budget_exhausted (spent {budget})"
    else:
        why = f"completed {total} cycles, convergence={converge[-1] if converge else 0:.2f}"

    return CycleProvenance(
        total_iterations=total,
        max_allowed=max_cycles,
        why_stopped=why,
        convergence_history=converge,
        quality_history=quality,
        budget_spent=budget,
        budget_limit=1000,
    )


# ---------------------------------------------------------------------------
# Main audit — полный provenance stack
# ---------------------------------------------------------------------------

def audit_pipeline(
    extraction: dict | None = None,
    bundle_verdicts: dict | None = None,
    bundle_confidence: float = 0.0,
    weight_matrix=None,
    route_decision=None,
    integration_event=None,
    cycle_history: list[dict] | None = None,
    max_cycles: int = 5,
    budget: int = 1000,
) -> dict:
    """Полный аудит pipeline с provenance chain.

    Возвращает словарь (не dataclass — для JSON-сериализации):
    {
      "provenance": { ... },
      "integrity": { "score": float, "warnings": [...] },
      "gaps": [...],
      "escalation_required": bool
    }
    """
    provenance = ProvenanceChain(assertion_text=(extraction or {}).get("assertion", ""))

    # Term selection provenance
    if extraction:
        provenance.terms = audit_term_selection(extraction)
    # Question selection provenance
    if bundle_verdicts:
        provenance.cycle = audit_cycle(cycle_history, max_cycles, budget)
        provenance.questions = audit_question_selection(bundle_verdicts, bundle_confidence, provenance.cycle)
    # Verdict
    if route_decision is not None:
        provenance.verdict = route_decision.verdict if hasattr(route_decision, "verdict") else route_decision.get("verdict", "?")
    provenance.confidence = bundle_confidence

    # Integrity score
    integrity, warnings = _compute_integrity(provenance)

    # Gaps
    gaps = _find_gaps(provenance)

    return {
        "provenance": {
            "assertion_text": provenance.assertion_text,
            "terms": [vars(t) for t in provenance.terms],
            "questions": [vars(q) for q in provenance.questions],
            "cycle": vars(provenance.cycle) if provenance.cycle else None,
            "verdict": provenance.verdict,
            "confidence": provenance.confidence,
        },
        "integrity": {"score": integrity, "warnings": warnings},
        "gaps": gaps,
        "escalation_required": integrity < 0.4 or len(gaps) >= 3,
    }


def _compute_integrity(prov: ProvenanceChain) -> tuple[float, list[str]]:
    """Вычисляет integrity score на основе полноты provenance."""
    warnings = []
    score = 0.8  # базовый

    # Term coverage
    if prov.terms:
        covered = sum(1 for t in prov.terms if t.why_selected != "unknown")
        score *= covered / len(prov.terms)
    else:
        warnings.append("no term provenance: extraction data missing")
        score *= 0.5

    # Question coverage
    if prov.questions:
        with_rationale = sum(1 for q in prov.questions if q.why_this_question != "unknown")
        score *= with_rationale / len(prov.questions)

        # Question quality
        avg_quality = sum(q.answer_quality for q in prov.questions) / len(prov.questions)
        if avg_quality < 0.5:
            warnings.append(f"low avg question quality: {avg_quality:.2f}")
            score *= 0.8

    # Cycle
    if prov.cycle:
        if not prov.cycle.why_stopped:
            warnings.append("cycle termination reason missing")
            score *= 0.7
        if prov.cycle.total_iterations == prov.cycle.max_allowed:
            warnings.append(f"triggered cycle limit ({prov.cycle.max_allowed}) — may be incomplete")
            score *= 0.9

    # Verdict
    if not prov.verdict:
        warnings.append("no verdict in provenance")
        score *= 0.3

    return round(min(max(score, 0.0), 1.0), 3), warnings


def _find_gaps(prov: ProvenanceChain) -> list[str]:
    """Находит gaps в provenance chain."""
    gaps = []
    # Term gaps
    for t in prov.terms:
        if not t.used_in_heuristics:
            gaps.append(f"term '{t.term}' ({t.source_context}) extracted but not used in any heuristic")
        if t.rejected_alternatives:
            gaps.append(f"term '{t.term}': {len(t.rejected_alternatives)} alternatives rejected without explicit rationale")
    # Question gaps
    for q in prov.questions:
        if q.answer_quality < 0.5:
            gaps.append(f"question {q.heuristic_id} has low answer quality ({q.answer_quality:.2f})")
    # Cycle gaps
    if prov.cycle and prov.cycle.total_iterations == 0 and prov.questions:
        gaps.append("0 iterations — single pass, no reflexion cycle")
    return gaps


# ===========================================================================
# CLI entry point
# ===========================================================================

def main(argv: list[str] | None = None) -> int:
    """CLI: python scripts/eanchor_audit.py --assertion "..." --json"""
    import argparse
    ap = argparse.ArgumentParser(description="E-Anchor Deep Provenance Audit")
    ap.add_argument("--assertion", default="Integrate Arize Phoenix PXI for tracing LLM calls",
                    help="Assertion text to audit")
    ap.add_argument("--json", action="store_true", help="JSON output")
    args = ap.parse_args(argv)

    # Simulate extraction
    extraction = {
        "assertion": args.assertion,
        "subject": "Arize Phoenix PXI",
        "action": "integrate",
        "mechanism": "tracing",
        "goal": "LLM observability",
    }

    # Simulate heuristic results (as would come from pipeline)
    from eanchor_heuristic import HeuristicResult
    verdicts = {
        "E14": HeuristicResult("E14", "NOT_OVERKILL", 0.30, sources_cited=1, blind_spots=["scope unclear"]),
        "E16": HeuristicResult("E16", "OK", 0.40, sources_cited=4),
        "E17": HeuristicResult("E17", "OK", 0.35, sources_cited=2),
        "E18": HeuristicResult("E18", "NOT_REDUNDANT", 0.25, sources_cited=0),
        "E20": HeuristicResult("E20", "UNCERTAIN", 0.50),
    }
    from eanchor_route import RouteDecision
    route = RouteDecision(verdict="REJECT", rationale="A<0.4 & B<0.5", blockers=["scope unclear"])
    cycle_hist = [{"convergence": 0.6, "quality": 0.5}, {"convergence": 0.8, "quality": 0.7}]

    result = audit_pipeline(
        extraction=extraction,
        bundle_verdicts=verdicts,
        bundle_confidence=0.52,
        route_decision=route,
        cycle_history=cycle_hist,
        max_cycles=5,
    )

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        prov = result["provenance"]
        print("=" * 70)
        print("DEEP PROVENANCE AUDIT")
        print("=" * 70)
        print(f"\nAssertion: {prov['assertion_text']}")
        print(f"Verdict:   {prov['verdict']} (confidence={prov['confidence']:.2f})")
        print(f"Integrity: {result['integrity']['score']:.3f}")
        print(f"Escalate:  {result['escalation_required']}")
        print()
        print("--- Term Selection Provenance ---")
        for t in prov["terms"]:
            print(f"  {t['term']:25s} [{t['source_context']:10s}] rule: {t['why_selected'][:60]}")
            if t["rejected_alternatives"]:
                print(f"  {'':25s}  rejected: {', '.join(t['rejected_alternatives'][:3])}")
        print()
        print("--- Question Selection Provenance ---")
        for q in prov["questions"]:
            print(f"  {q['heuristic_id']:5s} quality={q['answer_quality']:.2f} weight={q['contributed_weight']:.2f}")
            print(f"        {q['why_this_question'][:80]}")
        if prov["cycle"]:
            c = prov["cycle"]
            print()
            print(f"--- Cycle Provenance ---")
            print(f"  Iterations: {c['total_iterations']}/{c['max_allowed']}")
            print(f"  Why stopped: {c['why_stopped']}")
            print(f"  Convergence: {[f'{x:.2f}' for x in c['convergence_history']]}")
            print(f"  Budget: {c['budget_spent']}/{c['budget_limit']}")
        print()
        print("--- Gaps ---")
        for g in result["gaps"]:
            print(f"  ⚠ {g}")
        print()
        print("--- Integrity Warnings ---")
        for w in result["integrity"]["warnings"]:
            print(f"  ⚠ {w}")
        print()

    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
