"""scripts/handlers/variable_handler.py — извлечение key=value пар из блоков промпта.

Извлекает: ключ=значение → type=data или type=text claim.
M4: фильтр пустых ключей/значений.
"""
from __future__ import annotations

import re

_VAR_RE = re.compile(
    r"(?P<key>[a-zA-Z_]\w{1,30})\s*[=:]\s*(?P<value>[\d.]+)", re.I
)

# Известные ключи — что знаем как обрабатывать
_KNOWN_KEYS: dict[str, str] = {
    "project_scale": "int",
    "max_blockers": "int",
    "learning_rate": "float",
    "confidence": "float",
    "budget": "int",
    "tokens_spent": "int",
    "context_size": "int",
    "overlap_score": "float",
    "overkill_depth": "int",
}


def extract_variables(text: str) -> list[dict]:
    """Извлекает key=value пары из текста.

    M4: фильтр — key и value непустые, длина key > 1.

    Returns:
        Список dict: {type, subtype, key, value, value_type}
    """
    if not text:
        return []

    results = []
    for match in _VAR_RE.finditer(text):
        key = match.group("key").strip()
        value_str = match.group("value").strip()

        # M4: фильтр пустых
        if len(key) <= 1 or not value_str:
            continue

        try:
            value_type = _KNOWN_KEYS.get(key, "float")
            if value_type == "int":
                value = int(float(value_str))
            else:
                value = float(value_str)
        except ValueError:
            continue

        results.append({
            "type": "data",
            "subtype": f"var_{key}",
            "key": key,
            "value": value,
            "value_type": value_type,
            "text": match.group().strip()[:100],
        })

    return results


def is_metric(key: str) -> bool:
    """Проверяет, является ли ключ метрикой (а не переменной конфига)."""
    metric_prefixes = ("integrity", "confidence", "quality", "convergence", "precision", "recall")
    return any(key.lower().startswith(p) for p in metric_prefixes)