"""E22 Adversarial Auditor — эвристика для ревью артефактов.

Использование::

    # OpenCode:
    subagent(agent="general", prompt=f"[E22 Adversarial Auditor]
    target: {artifact}
    scope: logic
    content: {content}")

    # Hermes (через delegate_task):
    auditor_result = await delegate_task(
        goal=f"[E22 Adversarial Auditor]
        target: {path}
        scope: logic/data/code
        content: {text}")
"""
from __future__ import annotations

SCOPE_FORMATS = {
    "logic": """
### E22: Аудит логики
1. Найди все неявные допущения в аргументации
2. Проверь целостность причинно-следственных связей
3. Оцени, достаточно ли данных для каждого вывода
4. Выяви циклические или тавтологические конструкции
""",
    "data": """
### E22: Аудит данных
1. Проверь актуальность источников
2. Оцени достаточность объёма выборки/данных
3. Выяви потенциальные смещения (selection bias, confirmation bias)
4. Проверь соответствие метрик заявленной цели
""",
    "code": """
### E22: Аудит кода
1. Найди скрытые побочные эффекты
2. Проверь обработку граничных случаев
3. Оцени устойчивость к некорректному входу
4. Проверь соблюдение инвариантов
""",
}


def e22_prompt(target: str, content: str, scope: str = "logic") -> str:
    """Собрать промпт для E22 Auditory."""
    fmt = SCOPE_FORMATS.get(scope, SCOPE_FORMATS["logic"])
    return (
        f"[E22 Adversarial Auditor]\n"
        f"target: {target}\n"
        f"scope: {scope}\n"
        f"content: {content}"
        f"{fmt}"
    )