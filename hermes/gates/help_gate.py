"""Help gate: on a DOM tool error, return an actionable help line.

Mirrors `opencode/gates/help_gate.js` — advisory, never blocks the prompt,
never changes the tool outcome. The texts come from the canonical
`opencode/HELP_DATA.py` (or a local snapshot).

Usage::

    from hermes.gates.help_gate import apply_help_gate
    result = apply_help_gate("dom_claim", {"error": "MISSING_FIELD", ...})
    if result:
        inject into context: result["help"]
"""
from __future__ import annotations

# Minimal help subset (full dictionary is in opencode/HELP_DATA.py)
# Key = tool_name, value = short help text (≤500 chars)
_MINIMAL_HELP: dict[str, str] = {
    "dom_describe": (
        "Тебе НУЖНО: 1) Вызвать dom_describe({}) первым делом в новой сессии. "
        "2) Запомнить state, profile, branches и review_level. "
        "3) Если state=NOT_STARTED — вызвать dom_start с запросом заказчика. "
        "4) Если state=FOREIGN_BASE — решить, твоя ли это база (adopt). "
        "5) Брать коды веток только из branches, не придумывать свои."
    ),
    "dom_start": (
        "Тебе НУЖНО: 1) Передать request дословно — он станет неизменным корневым claim. "
        "2) При необходимости добавить goal одной строкой и branches (по умолчанию [\"main\"]). "
        "3) Помнить: повтор с тем же request безопасен, другой request даст ROOT_CONFLICT. "
        "4) adopt=true — только если база в каталоге действительно твой проект."
    ),
    "dom_claim": (
        "Тебе НУЖНО: 1) Взять branch из dom_describe (или plan_task — тогда branch вычислится сам). "
        "2) Выбрать type и передать непустой text дословно. "
        "3) Добавить обязательные для типа поля: decision→rationale, quote→source_ref. "
        "4) Сохранить claim_id: он нужен для dom_update, basis и dom_context."
    ),
    "dom_update": (
        "Тебе НУЖНО: 1) Найти claim_id через dom_find и прочитать текущую версию. "
        "2) Передать полный новый text и непустой reason. "
        "3) Передать expected_current=claim_id прочитанной версии. "
        "4) Если текущая версия чужая и не подходит — mode=fork."
    ),
    "dom_find": (
        "Тебе НУЖНО: 1) Передать query (подстрока) или оставить пустым — вернутся последние claims. "
        "2) Сузить поиск через branch/type/plan_task/keyword/current_only. "
        "3) Взять claim_id из matches для basis, dom_update или dom_context."
    ),
    "dom_plan_status": (
        "Тебе НУЖНО: 1) Вызвать без аргументов. "
        "2) Посмотреть has_plan, open_items, plan_check_due, conflicts и request. "
        "3) Если has_plan=false — отправить план через dom_plan_ingest. "
        "4) Если conflicts непусты — прочитать dom_plan_tree и свести изменения."
    ),
    "dom_plan_ingest": (
        "Тебе НУЖНО: 1) Взять source_revision из dom_plan_status как base_revision. "
        "2) Передать plan нумерованными пунктами. "
        "3) При PLAN_CONFLICT прочитать dom_plan_tree, слить изменения и повторить."
    ),
    "dom_help": (
        "Тебе НУЖНО: 1) Передать имя инструмента в tool. "
        "2) Прочитать usage, preconditions и common_errors. "
        "3) При ошибке любого инструмента вызвать dom_help с его именем."
    ),
    "_default": (
        "Тебе НУЖНО: 1) Вызвать dom_help({tool: \"<tool_name>\"}) для подробной справки. "
        "2) Проверить аргументы. 3) Повторить вызов."
    ),
}

_ERROR_STATUSES = {"error", "failed", "failure", "denied"}


def help_for(tool_name: str) -> str:
    """Help text for a DOM tool; unknown tools get the default."""
    return _MINIMAL_HELP.get(tool_name, _MINIMAL_HELP["_default"])


def is_error_event(event: dict, output: dict | None = None) -> bool:
    """Does this tool event describe a failed call?"""
    if event.get("error"):
        return True
    status = event.get("status") or (event.get("outcome") or {}).get("status") or (event.get("result") or {}).get("status")
    if isinstance(status, str) and status.lower() in _ERROR_STATUSES:
        return True
    result = event.get("result") or output or {}
    return bool(result.get("isError") or result.get("error"))


def normalize_tool_name(value: str | None) -> str:
    """Normalize MCP-prefixed tool name back to dom_*."""
    if not isinstance(value, str):
        return ""
    if "_" in value and not value.startswith("dom_"):
        parts = value.split("_", 1)
        if len(parts) == 2:
            return parts[1].split("_")[-1] if "dom_" in parts[1] else parts[1]
    return value


def apply_help_gate(event: dict, output: dict | None = None) -> dict | None:
    """Pure decision: which help, if any, belongs to this tool event.

    Returns ``{"tool": str, "help": str}`` when help is available and the
    event describes a failure, or ``None`` otherwise.
    """
    if not is_error_event(event, output):
        return None
    tool_name = normalize_tool_name(event.get("tool") or event.get("toolID") or event.get("name") or "")
    if not tool_name.startswith("dom_"):
        return None
    return {"tool": tool_name, "help": help_for(tool_name)}