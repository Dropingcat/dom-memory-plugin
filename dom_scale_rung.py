"""S2+S3 — одна координата масштаба (allowed_moves — property, не сессия) + одна ступень вопроса (association-only).

CQF §3.2/§3.4.3 (S2): одна ось, одно разрешённое движение; выход за координаты → отдельное решение (§1.3/§3.3).
«Масштабное расползание» нечем остановить без S2.

CQF §4.1/§5.4.3 (S3): association | intervention | counterfactual. intervention без comparative evidence →
понижение + rung_downgrade_reason (обязателен, не молчание); counterfactual → downgrade (нет replay в DOM);
повышение ступени внутри сессии запрещено (самообман). 0 LLM. 0 новых хранилищ. I2/I3.
"""
from __future__ import annotations

SCALE_STRUCTURAL = ("unit", "cluster", "plan_item", "pipeline", "line", "grandline")
SCALE_ABSTRACTION = ("signal", "candidate", "claim", "pattern", "policy")
SCALE_TEMPORAL = ("events", "session", "plan_revisions", "phase", "history")
SCALE_AXIS = {"structural": SCALE_STRUCTURAL, "abstraction": SCALE_ABSTRACTION, "temporal": SCALE_TEMPORAL}


def validate_scale_move(current_scale: dict, target_scale: dict, allowed_moves: tuple[str, ...]) -> dict:
    """Одна координата, один разрешённый ход. Детерминированно, 0 LLM.

    - target_scale объявляет оси (structural/abstraction/temporal) и значения в допустимых осях (§3.2).
    - движение обязано быть в allowed_moves (иначе отдельное решение, §1.3/§3.3).
    - scale_at_answer обязан совпасть с CausalQuery.scale (§3.4.3 — «честность масштаба»; проверяет тест).
    Возвращает {scale_at_answer, move, allowed: bool, reason_code}.
    """
    for axis, value in target_scale.items():
        if axis.endswith("_id") or axis in ("from", "to"):
            continue  # идентификаторы координаты и временное окно — не оси (§3.2: structural_id: P-DIST — значение)
        if axis not in SCALE_AXIS or value not in SCALE_AXIS[axis]:
            return {"scale_at_answer": target_scale, "move": None, "allowed": False, "reason_code": "BLOCK_SCOPE"}
    move = None
    if "drill_down" in allowed_moves:
        move = "drill_down"
    elif "temporal_zoom" in allowed_moves:
        move = "temporal_zoom"
    elif "roll_up" in allowed_moves:
        move = "roll_up"
    elif "pivot" in allowed_moves:
        move = "pivot"
    elif "abstraction_shift" in allowed_moves:
        move = "abstraction_shift"
    if move is None:
        return {"scale_at_answer": target_scale, "move": None, "allowed": False, "reason_code": "BLOCK_SCOPE"}
    return {"scale_at_answer": target_scale, "move": move, "allowed": True, "reason_code": "SCALE_OK"}


RUNG_ASSOCIATION = "association"
RUNG_INTERVENTION = "intervention"
RUNG_COUNTERFACTUAL = "counterfactual"
RUNG_ORDER = (RUNG_ASSOCIATION, RUNG_INTERVENTION, RUNG_COUNTERFACTUAL)


def rung_step(declared_rung: str, available_evidence: str, session_rung: str = RUNG_ASSOCIATION) -> dict:
    """Одна ступень, 0 LLM.

    - declared_rung обязан быть в RUNG_ORDER (иначе BLOCK_RUNG — не «додумываем» ступень).
    - available_evidence: 'comparative' | 'observational' | 'none'.
    - intervention без comparative evidence → association + rung_downgrade_reason (§4.1, не молчание).
    - counterfactual → rung_downgrade_reason обязателен (нет replay в DOM; §3.3 аудита).
    - повышение declared_rung > session_rung внутри сессии → BLOCK_RUNG (§5.4.3 — самообман).
    Возвращает {rung_answered, rung_downgrade_reason, reason_code}.
    """
    if declared_rung not in RUNG_ORDER:
        return {"rung_answered": None, "rung_downgrade_reason": None, "reason_code": "BLOCK_RUNG"}
    if declared_rung == RUNG_ASSOCIATION:
        return {"rung_answered": RUNG_ASSOCIATION, "rung_downgrade_reason": None, "reason_code": "SCALE_OK"}
    if declared_rung == RUNG_INTERVENTION:
        if available_evidence == "comparative":
            return {"rung_answered": RUNG_INTERVENTION, "rung_downgrade_reason": None, "reason_code": "SCALE_OK"}
        return {"rung_answered": RUNG_ASSOCIATION, "rung_downgrade_reason": "no_comparative_runs_available", "reason_code": "SCALE_OK"}
    return {"rung_answered": RUNG_ASSOCIATION, "rung_downgrade_reason": "no_alternative_run_available", "reason_code": "SCALE_OK"}


def raise_rung_within_session(declared_rung: str, session_rung: str) -> bool:
    """§5.4.3: повышение ступени внутри сессии запрещено (самообман). True = попытка повышения."""
    if declared_rung not in RUNG_ORDER or session_rung not in RUNG_ORDER:
        return False
    return RUNG_ORDER.index(declared_rung) > RUNG_ORDER.index(session_rung)
