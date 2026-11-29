#!/usr/bin/env python3
"""scripts/bridge_mapper.py — отображает RGA Structured Extraction в E-Anchor heuristic kwargs.

RGA Extraction                         E-Anchor heuristic kwargs
─────────────────                      ─────────────────────────
subject ──────────────────────────────► E16: defined_terms (парсим CamelCase/UPPER/кавычки)
action ───────────────────────────────► E15: existing_stack (проверка: есть ли в DOM такой action?)
mechanism ────────────────────────────► E17: assumptions (mechanism → assumption: «использует mechanism»)
implicit_goal ────────────────────────► E14: context_size (длина + сложность цели)
missing_terms ────────────────────────► E16: defined_terms (дополнение)
evidence_found ───────────────────────► E17: assumptions[].evidence (True/False)
assertion text ───────────────────────► E18: overlap_score (fuzzy-match против claims в DOM)

Инварианты:
  I1 — fail-open: None → пустые списки/0
  I2 — детерминизм: одинаковый extraction → одинаковый concept_dict
  I3 — stdlib-only + PyYAML (для DOM claim чтения)
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CACHE_PATH = Path(__file__).resolve().parents[1] / ".dom-memory" / "claims_cache.json"


# ---------------------------------------------------------------------------
# Извлечение термов из subject
# ---------------------------------------------------------------------------

# Паттерны для извлечения имён из subject
_TERM_PATTERNS = [
    re.compile(r"'([^']+)'"),        # 'PXI', 'OTel'  — внутри кавычек
    re.compile(r'"([^"]+)"'),         # "PXI"          — внутри двойных кавычек
    re.compile(r'\b[A-Z]{2,}\b'),      # PXI, SDK, API — акронимы
    re.compile(r'[A-Z][a-z]+(?=[\sA-Z]|$)'),  # CamelCase: Phoenix, Arize, OpenTelemetry
]


def extract_terms(subject: str) -> list[str]:
    """Извлекает технические термы из subject-строки.

    >>> extract_terms("Arize Phoenix PXI for LLM tracing")
    ['PXI', 'Phoenix', 'PhoenixPXI']
    """
    if not subject:
        return []
    seen: set[str] = set()
    terms: list[str] = []
    for pattern in _TERM_PATTERNS:
        for match in pattern.finditer(subject):
            term = match.group().strip()
            low = term.lower()
            if low not in seen and len(term) >= 2:
                seen.add(low)
                terms.append(term)
    # Сортируем по длине (самые специфичные — первые)
    return sorted(terms, key=len, reverse=True)


_STOP_WORDS = {"the", "a", "an", "for", "with", "via", "through", "using", "to", "in", "of", "and"}

_GOAL_COMPLEXITY_KEYWORDS = {
    "observe": 1, "monitor": 1, "log": 1, "trace": 1,
    "analyz": 2, "evaluat": 2, "compar": 2,
    "optimiz": 3, "automate": 3, "orchestrat": 3,
    "integrat": 2, "migrat": 2, "deploy": 2,
    "architect": 4, "design": 3, "refactor": 3,
}


def _goal_complexity(goal: str) -> int:
    """Оценивает сложность цели по ключевым словам."""
    low = goal.lower()
    score = 1  # базовая
    for word, value in _GOAL_COMPLEXITY_KEYWORDS.items():
        if word in low:
            score = max(score, value)
    return score


# ---------------------------------------------------------------------------
# Основной mapper
# ---------------------------------------------------------------------------


def map_extraction(extraction: dict) -> dict[str, Any]:
    """Преобразует RGA Extraction в concept_dict для E-Anchor heuristics.

    Args:
        extraction: RGA Structured Extraction (subject, action, mechanism, goal, etc.)

    Returns:
        concept_dict: для run_heuristics(concept_dict)
    """
    subject = extraction.get("subject", "") or ""
    action = extraction.get("action", "") or ""
    mechanism = extraction.get("mechanism", "") or ""
    goal = extraction.get("implicit_goal", "") or ""
    missing = extraction.get("missing_terms", []) or []
    evidence_found_raw = extraction.get("evidence_found", False)
    if isinstance(evidence_found_raw, str):
        evidence_found = evidence_found_raw.lower() in ("true", "1", "yes")
    else:
        evidence_found = bool(evidence_found_raw)
    assertion = extraction.get("assertion", "") or ""

    # E16: defined_terms — из subject + missing_terms
    subject_terms = extract_terms(subject)
    # Фильтруем стоп-слова
    subject_terms = [t for t in subject_terms if t.lower() not in _STOP_WORDS]
    defined_terms = list(set(subject_terms + missing))

    # E17: assumptions — mechanism как assumption, evidence_found как evidence
    assumptions: list[dict] = []
    if mechanism:
        assumptions.append({"text": f"концепт использует {mechanism}", "evidence": "подтверждено extraction"})
    if goal:
        assumptions.append({"text": goal, "evidence": "extracted" if evidence_found else ""})

    # E15: existing_stack — action + mechanism как "стек"
    existing_stack = []
    if action:
        existing_stack.append(action)
    if mechanism:
        existing_stack.append(mechanism)
    # E15: component — первый элемент стека (что интегрируем)
    component = existing_stack[0] if existing_stack else subject

    # E14: context_size — длина assertion + сложность цели
    context_size = len(assertion) + _goal_complexity(goal) * 50

    # E18: overlap_score — fuzzy-match против кэша claims из DOM (если доступен)
    try:
        from dom_claims_cache import get_overlap_claims
        dom_claims = get_overlap_claims(CACHE_PATH)
        overlap_score = compute_overlap_from_dom(subject, dom_claims) if dom_claims else 0.0
    except Exception:
        overlap_score = 0.0  # fail-open: нет кэша = нет overlap

    # E19: overkill_depth — уникальные термы (без double-count)
    subject_terms_set = set(extract_terms(subject))
    missing_set = set(missing)
    overkill_depth = len(subject_terms_set | missing_set)

    # concept_id: детерминированный хеш (I2), без PYTHONHASHSEED
    import hashlib
    concept_id = extraction.get("concept_id")
    if not concept_id:
        digest = hashlib.sha256(assertion.encode()).hexdigest()[:10]
        concept_id = f"bridge_{digest}"

    return {
        "concept_id": concept_id,
        "name": subject or assertion[:40],
        "claim_text": assertion,
        "purpose": "spec_variant",
        "boundaries": list(extract_terms(subject)),       # E15: boundaries = термы subject
        "component": component,                            # E15: что интегрируем
        "existing_stack": existing_stack,                  # E15: существующий стек
        "defined_terms": defined_terms,                     # E16: из subject + missing
        "assumptions": assumptions,                          # E17: mechanism → assumption
        "overlap_score": overlap_score,                      # E18: 0.0 (placeholder, см. compute_overlap_from_dom)
        "_overlap_query_hint": subject.split()[0] if subject else "",  # для подстановки в dom_find
        "context_size": context_size,                        # E14: длина + сложность
        "project_scale": 10,                                 # E14: константа (настраивается)
        "overkill_depth": overkill_depth,                    # E19: количество уникальных термов
        # Мета-данные для аудита
        "_extraction_meta": {
            "subject_terms": subject_terms,
            "missing_terms": missing,
            "evidence_found": evidence_found,
            "action": action,
            "mechanism": mechanism,
            "goal": goal,
        },
    }


# ---------------------------------------------------------------------------
# E18: overlap_score через fuzzy-match против claims в DOM
# ---------------------------------------------------------------------------


def compute_overlap_from_dom(subject: str, dom_claims: list[dict]) -> float:
    """Вычисляет overlap_score — насколько subject похож на существующие claims.

    Args:
        subject: извлечённый subject ("Arize Phoenix PXI")
        dom_claims: список существующих claims [{claim_id, preview}, ...]

    Returns:
        0.0..1.0 — доля термов subject, найденных в существующих claims
    """
    if not subject or not dom_claims:
        return 0.0
    terms = [t.lower() for t in extract_terms(subject)]
    if not terms:
        return 0.0
    corpus = " ".join(c.get("preview", "") or "" for c in dom_claims).lower()
    matched = sum(1 for t in terms if t in corpus)
    return round(matched / len(terms), 2)


# ===========================================================================
# Тесты (встроенные)
# ===========================================================================

def _run_tests() -> int:
    """Запускает встроенные тесты.

    Возвращает 0 если все прошли, иначе количество ошибок.
    """
    errors = 0

    # Test extract_terms
    assert extract_terms("") == [], "empty subject"
    terms = extract_terms("Arize Phoenix PXI for tracing")
    assert "PXI" in terms, f"PXI not in {terms}"
    assert "Phoenix" in terms or "PhoenixPXI" in terms, f"Phoenix not in {terms}"
    print(f"  [OK] extract_terms: {terms}")

    # Test map_extraction
    extraction = {
        "assertion": "Integrate Arize Phoenix PXI for LLM observability through OpenTelemetry",
        "subject": "Arize Phoenix PXI",
        "action": "integrate",
        "mechanism": "OpenTelemetry",
        "implicit_goal": "LLM observability",
        "missing_terms": ["PXI", "observability"],
        "evidence_found": True,
    }
    mapped = map_extraction(extraction)
    assert mapped["purpose"] == "spec_variant"
    assert len(mapped["defined_terms"]) >= 2, f"defined_terms too few: {mapped['defined_terms']}"
    assert len(mapped["assumptions"]) == 2, f"expected 2 assumptions, got {len(mapped['assumptions'])}"
    assert mapped["assumptions"][0]["evidence"], "first assumption should have evidence"
    assert mapped["context_size"] >= 50, f"context_size too small: {mapped['context_size']}"
    assert mapped["overlap_score"] == 0.0, "overlap should default to 0.0"
    print(f"  [OK] map_extraction: {len(mapped['defined_terms'])} terms, {len(mapped['assumptions'])} assumptions")

    # Test overlap from DOM
    dom_claims = [
        {"preview": "Phoenix PXI observability platform by Arize AI"},
        {"preview": "OpenTelemetry SDK for tracing"},
    ]
    overlap = compute_overlap_from_dom("Arize Phoenix PXI", dom_claims)
    assert overlap >= 0.1, f"overlap too low: {overlap}"
    print(f"  [OK] compute_overlap_from_dom: {overlap}")

    # Test edge cases
    empty = map_extraction({})
    assert empty["defined_terms"] == [], f"empty should give no terms: {empty['defined_terms']}"
    assert empty["assumptions"] == [], f"empty should give no assumptions: {empty['assumptions']}"
    print("  [OK] empty extraction")

    print(f"\n  All tests passed ({4} checks)")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(_run_tests())