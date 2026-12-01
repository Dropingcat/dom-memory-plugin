"""S2+S3 — одна координата масштаба (allowed_moves, property не сессия) + одна ступень вопроса (association-only).

ISRL §3.2/§3.4.3 (S2): одна ось, одно разрешённое движение; выход за координаты → отдельное решение.
CQF §4.1/§5.4.3 (S3): association-only; intervention без comparative evidence → понижение + rung_downgrade_reason (обязателен, не молчание); counterfactual → downgrade (нет replay в DOM); повышение ступени внутри сессии запрещено (самообман).

0 LLM. 0 новых хранилищ. RED → GREEN → REFACTOR.
"""
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dom_memory import UnitRef, dom_find  # type: ignore
from dom_scale_rung import validate_scale_move, rung_step, raise_rung_within_session  # type: ignore


# ── S2: одна координата, один allowed_moves ──
def test_scale_one_allowed_move():
    """RED: 3 оси объявлены (structural/abstraction/temporal), значение в допустимой оси.
    Движение обязано быть в allowed_moves; scale_at_answer = target (§3.4.3)."""
    target = {"structural": "unit", "structural_id": "U-2210"}
    res = validate_scale_move({"structural": "pipeline"}, target, ("drill_down", "temporal_zoom"))
    assert res["allowed"] is True
    assert res["reason_code"] == "SCALE_OK"
    assert res["scale_at_answer"] == target


def test_scale_move_not_in_allowed_moves_blocked():
    """RED: движение вне allowed_moves → отдельное решение (§1.3/§3.3), не «блуждающий retrieval»."""
    target = {"structural": "grandline", "structural_id": "GL-1"}
    res = validate_scale_move({"structural": "unit"}, target, ())  # пустой allowed_moves
    assert res["allowed"] is False
    assert res["reason_code"] == "BLOCK_SCOPE"


def test_scale_unknown_axis_value_blocked():
    """RED: неизвестная ось / значение вне допустимой оси → BLOCK_SCOPE (§3.2: объявленные координаты)."""
    target = {"structural": "galaxy", "structural_id": "G-9"}  # galaxy ∉ SCALE_STRUCTURAL
    res = validate_scale_move({"structural": "unit"}, target, ("drill_down",))
    assert res["allowed"] is False
    assert res["reason_code"] == "BLOCK_SCOPE"
    # неизвестная ось тоже
    res2 = validate_scale_move({"structural": "unit"}, {"unknown_axis": "x"}, ("drill_down",))
    assert res2["allowed"] is False


def test_scale_zero_llm():
    """RED: validate_scale_move не вызывает LLM (ISRL §5.1 — детерминированная координата)."""
    import inspect, re
    src = inspect.getsource(validate_scale_move)
    body = re.sub(r'""".*?"""', "", src, flags=re.DOTALL)
    call_markers = ("openai", ".generate(", "model(", "chat(", "completion", "invoke(", "llm(")
    assert not any(m in body.lower() for m in call_markers)


# ── S3: одна ступень (association-only), rung_downgrade_reason обязателен ──
def test_rung_association_only():
    """RED: declared_rung=association → rung_answered=association, 0 повышений, 0 downgrade_reason."""
    res = rung_step("association", available_evidence="observational", session_rung="association")
    assert res["rung_answered"] == "association"
    assert res["rung_downgrade_reason"] is None
    assert res["reason_code"] == "SCALE_OK"


def test_rung_intervention_without_comparative_evidence_downgrades():
    """RED: intervention без comparative evidence → association + rung_downgrade_reason (не молчание, §4.1)."""
    res = rung_step("intervention", available_evidence="observational", session_rung="association")
    assert res["rung_answered"] == "association"
    assert res["rung_downgrade_reason"] == "no_comparative_runs_available"  # обязателен (M3)


def test_rung_counterfactual_downgrade_obligatory():
    """RED: counterfactual без replay → association + причина (§3.3 аудита; replay в DOM нет — не в срезе)."""
    res = rung_step("counterfactual", available_evidence="none", session_rung="association")
    assert res["rung_answered"] == "association"
    assert res["rung_downgrade_reason"] == "no_alternative_run_available"


def test_rung_raise_within_session_forbidden():
    """RED: повышение ступени внутри сессии запрещено (§5.4.3 — самообман).
    raise_rung_within_session(intervention, association) → True = попытка повышения."""
    assert raise_rung_within_session("intervention", "association") is True
    assert raise_rung_within_session("association", "association") is False
    assert raise_rung_within_session("association", "intervention") is False


def test_rung_unknown_rung_blocked():
    """RED: ступень вне RUNG_ORDER → BLOCK_RUNG (не «додумываем» ступень)."""
    res = rung_step("telepathy", available_evidence="observational", session_rung="association")
    assert res["rung_answered"] is None
    assert res["reason_code"] == "BLOCK_RUNG"


def test_rung_zero_llm():
    """RED: rung_step не вызывает LLM (CQF §4.1 — детерминированная ступень)."""
    import inspect, re
    src = inspect.getsource(rung_step)
    body = re.sub(r'""".*?"""', "", src, flags=re.DOTALL)
    call_markers = ("openai", ".generate(", "model(", "chat(", "completion", "invoke(", "llm(")
    assert not any(m in body.lower() for m in call_markers)
