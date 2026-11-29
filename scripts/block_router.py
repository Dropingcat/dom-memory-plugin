"""scripts/block_router.py — классификация блоков промпта.

E22 фиксы:
  - I2: явный priority order (порядок проверок зафиксирован)
  - I3: word boundaries у feedback patterns
  - M3: пустой текст → unknown, не factual
  - M1: 6 типов (не 8), счёт честный
"""
from __future__ import annotations

import re
from typing import Literal

BlockType = Literal[
    "verdict",      # ADOPT/ADAPT/REJECT/DEFER + веса
    "numeric",      # "51 tests", "80% coverage"
    "variable",     # "project_scale=10", "key=value"
    "decision",     # "We chose X because Y"
    "concept",      # spec_variant — известные технологии/инструменты
    "feedback",     # "нет, не так", "давай гони"
    "unknown",      # не классифицировано
]

# Priority order (I2: первый match wins)
_PATTERNS: list[tuple[BlockType, re.Pattern]] = [
    # 1. Verdict — cамый специфичный паттерн, ДО переменных
    ("verdict", re.compile(
        r"^(ADOPT|ADAPT|REJECT|DEFER|PENDING)\s*\(?\s*"
        r"(?:[A-Z]\s*=\s*[\d.]+\s*[,;]?\s*)*\)?\s*$", re.I | re.M
    )),
    # 2. Feedback — word boundaries (I3 fix)
    ("feedback", re.compile(
        r"\b(нет[,\s]|давай\s+гони|не\s+так|убери|"
        r"правильно|ошибка|не\s+надо|лишнее)\b", re.I
    )),
    # 3. Variable — key=value
    ("variable", re.compile(
        r"\b[a-z_]\w*\s*[=:]\s*[\d.]+", re.I
    )),
    # 4. Numeric — digit + noun
    ("numeric", re.compile(
        r"\b(\d+(?:\.\d+)?)\s+(тест|test|assertion|"
        r"файл|file|модул|module|секунд|second|процент|percent|%)\b", re.I
    )),
    # 5. Decision — trigger words + rationale
    ("decision", re.compile(
        r"(choose|select|decide|pick|выбрал|решил|"
        r"нужно|надо)\s+.{5,60}?"
        r"(because|since|as|due to|потому что|так как|поскольку)", re.I
    )),
]

_FALLBACK = "concept"  # если ничего не подошло — concept (L0 разберётся)


def classify_block(text: str) -> BlockType:
    """Классифицирует блок промпта.

    Args:
        text: Строка блока (одно утверждение или короткий параграф)

    Returns:
        BlockType: verdict, numeric, variable, decision, concept, feedback, unknown
    """
    if not text or not text.strip():
        return "unknown"

    stripped = text.strip()

    # Проверка по priority order (I2)
    for block_type, pattern in _PATTERNS:
        if pattern.search(stripped):
            return block_type

    return _FALLBACK


def classify_blocks(text: str) -> list[tuple[str, BlockType]]:
    """Разбивает текст на предложения и классифицирует каждое.

    Args:
        text: Полный текст сессии/промпта

    Returns:
        Список (текст_блока, тип)
    """
    if not text:
        return []

    blocks = []
    for line in text.split("\n"):
        line = line.strip()
        if not line or len(line) < 5:
            continue
        bt = classify_block(line)
        if bt != "unknown":
            blocks.append((line[:200], bt))

    if not blocks:
        blocks.append((text[:200], classify_block(text)))

    return blocks