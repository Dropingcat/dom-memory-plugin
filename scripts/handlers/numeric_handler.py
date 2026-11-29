"""scripts/handlers/numeric_handler.py — извлечение числовых данных из блоков промпта.

Извлекает: число + единица измерения → type=data claim.
"""
from __future__ import annotations

import re

_NUMERIC_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(тест(?:ов|а|ы)?|"
    r"tests?|"
    r"assertions?|"
    r"file(?:s)?|файл(?:ов|а)?|"
    r"модул(?:ь|я|ей)|modules?|"
    r"секунд(?:а|ы)?|seconds?|сек|"
    r"%|percent|процент(?:а|ов|)?|"
    r"tokens?|токен(?:а|ов|)?|"
    r"calls?|вызов(?:а|ов)?)\b",
    re.I,
)

# Маппинг noun → claim subtype
_SUBTYPE_MAP: dict[str, str] = {
    "test": "test_count", "тест": "test_count",
    "assertion": "assertion_count", "assertions": "assertion_count",
    "file": "file_count", "файл": "file_count",
    "module": "module_count", "модуль": "module_count",
    "second": "duration_s", "секунда": "duration_s", "сек": "duration_s",
    "%": "percent", "процент": "percent",
    "token": "token_count", "токен": "token_count",
    "call": "call_count", "вызов": "call_count",
}


def extract_numeric(text: str) -> list[dict]:
    """Извлекает все numeric-выражения из текста.

    Returns:
        Список claim-подобных dict: {type, subtype, value, unit, text}
    """
    if not text:
        return []

    results = []
    for match in _NUMERIC_RE.finditer(text):
        value_str, unit_raw = match.groups()
        unit = unit_raw.strip().lower()[:15]
        subtype = _SUBTYPE_MAP.get(unit, None)
        if subtype is None:
            # Try singular form (strip trailing 's')
            singular = unit.rstrip("s")
            subtype = _SUBTYPE_MAP.get(singular, f"numeric_{unit}")
        try:
            value = int(float(value_str)) if "." not in value_str else float(value_str)
        except ValueError:
            continue

        results.append({
            "type": "data",
            "subtype": subtype,
            "value": value,
            "unit": unit,
            "text": match.group().strip()[:100],
        })

    return results