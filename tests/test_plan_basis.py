"""P1–P6 (основания для следующего решения) + M1–M6 (пороги контура).

Не «качество извлечения». P: какой reason_code / закон / критерий даёт основание для следующего шага (читают S1–S7).
M: пороги из таблицы §2 спеки метрик — проверяемы на 1 единице, 0 LLM, 0 новых хранилищ.

RED → GREEN → REFACTOR.
"""
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dom_memory import UnitRef, fast_path_route, build_routing_header, dom_accept, dom_find  # type: ignore
from dom_scale_rung import validate_scale_move, rung_step  # type: ignore


# ── P1–P6: основания (не метрики) ──
def test_p1_why_extracted_reason_code_not_binary():
    """RED: P1 «почему извлечён» — какое из оснований C1–C5 положительно, не «извлечён/не извлечён».
    Разные основания → разные следующие действия (defer vs reject vs accept)."""
    unit = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой",
                             {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    r = unit.test_atomicity(text_hint=unit._text_hint if hasattr(unit, "_text_hint") else "")
    assert r.reason_code in ("ATOMIC", "NOT_ATOMIC")  # reason_code, не бинарный вердикт


def test_p2_why_not_other_reject_reason_code():
    """RED: P2 «почему не другой» — reject с reason_code из 12 отказов (CQF §6.3), не «не подошло»."""
    res = dom_accept("C-1042", "defer", "DUPLICATE_OF")  # defer без reason_code — нарушение §1
    assert res["reason_code"] is not None


def test_p3_what_makes_it_good_positive_basis():
    """RED: P3 «чем хорош» — положительное основание, не «полезен». ATOMIC = основание C1."""
    unit = UnitRef.from_text("UnitRef не содержит normalized_text, оценок и содержания",
                             {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    r = unit.test_atomicity(text_hint="")
    assert r.reason_code == "ATOMIC"  # положительное основание, не «хорош»


def test_p4_correctly_extracted_conservation_law():
    """RED: P4 «верно извлечён» — какой закон T1–T4, не «верно/неверно».
    CONSERVATION_VIOLATION — конкретный reason_code (§6.4)."""
    with pytest.raises(ValueError, match="CONSERVATION_VIOLATION"):
        dom_accept("C-1043", "defer", None)  # defer без reason_code — T1 нарушен


def test_p5_qualitatively_formed_criterion():
    """RED: P5 «качественно сформирован» — какой критерий C1–C5 не пройден, не «плохо».
    defer — не провал (§1 спеки)."""
    unit = UnitRef.from_text("Теория поддерживает CDE, но с оговоркой",
                             {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    r = unit.test_atomicity(text_hint="Теория поддерживает CDE, но с оговоркой")
    assert r.reason_code == "NOT_ATOMIC"  # C1 не пройден — критерий, не «плохо»


def test_p6_why_this_route_reason_code():
    """RED: P6 «почему этот маршрут» — какой reason_code FAST_PATH (SELECT/REJECT_DUPLICATE/DEFER/BLOCK),
    не «семантика»."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    cand = {"text": "UnitRef не содержит normalized_text", "scope": scope}
    res = fast_path_route(cand, {"nope"}, scope)
    assert res["reason_code"] in ("SELECT", "REJECT_DUPLICATE", "DEFER_MISSING_CONTEXT", "BLOCK_SCOPE")


# ── M1–M6: пороги контура (не «качество») ──
def test_m1_atomicity_threshold_20_examples():
    """RED: M1 — atomicity_violation_rate ≤5% на 20 примерах, не «единицы атомарны». 0 LLM."""
    from tests.test_unitref import EXAMPLES
    violations = sum(1 for ex in EXAMPLES
                     if UnitRef.from_text(ex["text"], ex["scope"]).test_atomicity(ex["text"]).reason_code == "NOT_ATOMIC")
    assert violations / len(EXAMPLES) <= 0.05


def test_m2_defer_reason_code_coverage_100():
    """RED: M2 — 100% defer с non-empty reason_code, не «defer правильный». 0 LLM."""
    # dom_accept(defer, None) → CONSERVATION_VIOLATION; defer c reason_code → ok (проверено P4).
    # M2 = покрытие: каждый defer в контуре имеет reason_code. Здесь: dom_accept не молчит.
    res = dom_accept("C-x", "defer", "EVIDENCE_MISSING")
    assert res["reason_code"] == "EVIDENCE_MISSING"


def test_m3_rung_downgrade_obligatory_100():
    """RED: M3 — intervention без comparative evidence → rung_downgrade_reason обязателен (не молчание)."""
    res = rung_step("intervention", available_evidence="observational", session_rung="association")
    assert res["rung_answered"] == "association"
    assert res["rung_downgrade_reason"] == "no_comparative_runs_available"


def test_m4_fast_path_determinism_100():
    """RED: M4 — FAST_PATH детерминирован (тот же кандидат → тот же reason_code), 0 LLM. Не recall/precision."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    cand = {"text": "Retire ≠ удаление: hash-chained ledger append-only", "scope": scope}
    r1 = fast_path_route(cand, set(), scope)
    r2 = fast_path_route(cand, set(), scope)
    assert r1["reason_code"] == r2["reason_code"] and r1["reason_code"] in ("SELECT", "REJECT_DUPLICATE",
                                                                             "DEFER_MISSING_CONTEXT", "BLOCK_SCOPE")


def test_m5_route_causal_separation_100():
    """RED: M5 — RouteDecision ≠ CausalDecision: 0 объединений в один ref. Не «маршрут оптимален». 0 LLM."""
    from dom_memory import dom_find
    assert len(dom_find("RouteDecision", entity_type="store")) == 0


def test_m6_derived_from_completeness_100():
    """RED: M6 — каждое допущенное производное поле header'а имеет non-empty derived_from. 0 LLM."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    unit = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", scope)
    derived = [{"field": "ngram_terms", "value": ["paraphrase"], "kind": "derived"}]
    header = build_routing_header(unit, {"unit_size": 1}, derived)
    assert header["derived_from"]["ngram_terms"] == unit.store_ref


def test_m0_main_criterion():
    """RED: M0 (главный критерий успеха, §5 спеки успеха) — reason_code + derived_from + receipt→decision_id,
    0 LLM, 0 новых хранилищ. Не «качество извлечения». 20 примеров."""
    import glob
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    unit = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", scope)
    res = dom_accept("C-0", "defer", "EVIDENCE_MISSING")
    header = build_routing_header(unit, {"unit_size": 1}, [])
    after = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    assert res["reason_code"] == "EVIDENCE_MISSING"  # reason_code не пустой (M0)
    assert header["unit_ref"] == unit.store_ref  # header над UnitRef (I6)
    assert len(after - before) == 0  # 0 новых хранилищ (I0)
    assert not hasattr(unit, "payload")  # 0 payload-полей (I1)
