#!/usr/bin/env python3
"""scripts/grain_extractor.py — извлечение зёрен из AI-сессий.

3 варианта (выбираются по уровню объекта):
  minimal  (50 LOC) — RE-based, без LLM, без метрик
  balanced (200 LOC) — гибрид RE+LLM, все метрики, фрактал
  full     (500 LOC) — полный pipeline, семантика (config)

Выбор варианта:
  leaf (level 0)   → minimal  (быстро, дешёво)
  task (level 1)   → balanced (стандарт)
  step (level 2)   → balanced (стандарт)
  branch (level 3) → full     (глубоко)
  root (level 4)   → full     (максимально)
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal, Optional

GRAIN_SCHEMA_VERSION = "grain/1"

# ===========================================================================
# 1. СТРУКТУРЫ
# ===========================================================================
class GrainType(str, Enum):
    PROBLEM = "problem"
    SOLUTION = "solution"
    DECISION = "decision"
    OBSERVATION = "observation"
    QUESTION = "question"
    CONCEPT = "concept"
    CODE = "code"
    FORMULA = "formula"

class GrainSource(str, Enum):
    AI = "ai"
    USER = "user"

class Variant(str, Enum):
    MINIMAL = "minimal"
    BALANCED = "balanced"
    FULL = "full"


@dataclass
class Grain:
    grain_id: str
    text: str
    source: GrainSource
    timestamp: str
    type: GrainType
    # optional
    context_ids: list[str] = field(default_factory=list)
    scope: str = ""
    fractal_parent: Optional[str] = None
    fractal_children: list[str] = field(default_factory=list)
    checksum: str = ""
    confidence: float = 0.0
    session_id: str = ""
    step_index: int = 0
    plan_task_refs: list[str] = field(default_factory=list)
    formalized_at: Optional[str] = None
    formalized_claim_id: Optional[str] = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class ExtractionMetrics:
    grain_count: int = 0
    unique_grain_count: int = 0
    connection_count: int = 0
    action_count: int = 0
    orphan_ratio: float = 0.0
    grain_to_action_ratio: float = 0.0
    duplicate_rate: float = 0.0
    fractal_max_depth: int = 0
    warnings: list[str] = field(default_factory=list)


# ===========================================================================
# 2. DISCARD RULES (общие для всех вариантов)
# ===========================================================================
GREETINGS = re.compile(
    r"^\s*(?:привет|здравствуй|ок|ok|okay|да|нет|понял|ладно|хорошо"
    r"|спасибо|thanks|bye|пока|давай|ага|угу|ну|так)\s*[.!]*\s*$",
    re.IGNORECASE,
)
TECHNICAL = re.compile(
    r"(?:исполняю скрипт|запускаю|выполняю|читаю файл"
    r"|ищу в|результат поиска|tool call|calling:|executing:|running:"
    r"|получаю данные|загружаю|использую инструмент)",
    re.IGNORECASE,
)
SEGMENT_BOUNDARY = re.compile(
    r"(?:^|\n)(?:(?:Проблема|Решение|Вывод|Observation|Decision"
    r"|Question|Note|Insight|Finding)\s*[:–—\-]"
    r"|[\-*]\s+|[0-9]+\.\s+|\n{2,})",
)


def is_greeting(text: str) -> bool:
    return bool(GREETINGS.match(text.strip()))


def is_technical(text: str) -> bool:
    return bool(TECHNICAL.search(text))


def fuzzy_duplicate(text: str, existing: list[str], threshold: float = 0.85) -> bool:
    """Проверка на fuzzy duplicate. Levenshtein ratio.
    Упрощённо: отношение общих слов к общему числу уникальных.
    """
    words = set(text.lower().split())
    if not words or any(not e for e in existing):
        return False
    for ex in existing:
        ex_words = set(ex.lower().split())
        if not ex_words:
            continue
        overlap = len(words & ex_words)
        union = len(words | ex_words)
        if union > 0 and overlap / union > threshold:
            return True
    return False


# ===========================================================================
# 3. VARIANTS
# ===========================================================================
class GrainExtractor:
    """Извлечение зёрен из текста. Вариант выбирается по уровню."""

    def __init__(self, variant: Variant | str = Variant.BALANCED):
        self.variant = Variant(variant)
        self._grains: list[Grain] = []
        self._texts: list[str] = []
        self._metrics = ExtractionMetrics()

    @staticmethod
    def select_variant(level: int) -> Variant:
        """Выбор варианта по уровню объекта (0=leaf...4=root)."""
        if level <= 0:
            return Variant.MINIMAL
        elif level <= 2:
            return Variant.BALANCED
        else:
            return Variant.FULL

    @property
    def grains(self) -> list[Grain]:
        return list(self._grains)

    @property
    def metrics(self) -> ExtractionMetrics:
        return self._metrics

    def extract(self, text: str, source: str = "ai",
                session_id: str = "", step_index: int = 0,
                plan_task_refs: list[str] | None = None) -> list[Grain]:
        """Извлечь зёрна из текста. Возвращает новые зёрна."""
        t0 = time.monotonic()
        new_grains: list[Grain] = []

        # Шаг 1: сегментация
        segments = self._segment(text)

        for seg in segments:
            # Discard
            if self._should_discard(seg):
                continue

            # Тип
            gtype = self._classify_type(seg)

            # Создаём зерно
            grain_id = self._make_id(seg)
            checksum = hashlib.sha256(seg.encode("utf-8")).hexdigest()

            # Дедупликация
            if self._dedup(seg, checksum):
                continue

            # Контекстные связи (balanced/full)
            ctx_ids = []
            if self.variant in (Variant.BALANCED, Variant.FULL):
                ctx_ids = self._find_context_links(seg, plan_task_refs or [])

            grain = Grain(
                grain_id=grain_id,
                text=seg,
                source=GrainSource(source),
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                type=GrainType(gtype),
                context_ids=ctx_ids,
                plan_task_refs=plan_task_refs or [],
                checksum=checksum,
                confidence=0.9 if self.variant == Variant.MINIMAL else 0.85,
                session_id=session_id,
                step_index=step_index,
            )

            # Фрактал (balanced/full)
            if self.variant in (Variant.BALANCED, Variant.FULL):
                self._assign_fractal(grain)

            self._grains.append(grain)
            self._texts.append(seg)
            new_grains.append(grain)

        elapsed = (time.monotonic() - t0) * 1000
        self._update_metrics(elapsed)
        return new_grains

    def _segment(self, text: str) -> list[str]:
        """Сегментация текста на proposition-границы."""
        segments = []
        # Сначала пробуем границы по ключевым маркерам
        parts = SEGMENT_BOUNDARY.split(text)
        for p in parts:
            p = p.strip()
            if len(p) < 15:
                continue
            # Если длинный — режем по предложениям
            if self.variant != Variant.MINIMAL and len(p) > 500:
                for sent in re.split(r'(?<=[.!?])\s+', p):
                    sent = sent.strip()
                    if len(sent) >= 15:
                        segments.append(sent)
            else:
                segments.append(p)
        return segments or ([text.strip()] if len(text.strip()) >= 15 else [])

    def _should_discard(self, text: str) -> bool:
        if is_greeting(text) or is_technical(text):
            return True
        if len(text.strip()) < 15:
            return True
        return False

    def _classify_type(self, text: str) -> str:
        """Rule-based классификация типа зерна."""
        low = text.lower()
        if re.search(r'(?:code|def |class |import |function|async def)', low):
            return "code"
        if re.search(r'(?:формул|уравнени|расчёт|вычисл)', low):
            return "formula"
        if re.search(r'(?:проблем|ошибк|баг|fail|error|issue)', low):
            return "problem"
        if re.search(r'(?:решение|предлага|рекоменд|fix|solve)', low):
            return "solution"
        if re.search(r'(?:решили|приняли|выбрали|decide|approve)', low):
            return "decision"
        if re.search(r'\?$|^(?:что|как|зачем|почему|когда|где)', low):
            return "question"
        if re.search(r'(?:концепц|подход|метод|архитектур)', low):
            return "concept"
        return "observation"

    def _make_id(self, text: str) -> str:
        """Уникальный ID зерна."""
        h = hashlib.md5(text.encode()).hexdigest()[:12]
        return f"GRN_{h}"

    def _dedup(self, text: str, checksum: str) -> bool:
        """Дедупликация (минимальная для всех вариантов)."""
        for existing in self._grains:
            # Exact match
            if existing.checksum == checksum:
                return True
            # Fuzzy (только для balanced/full)
            if self.variant != Variant.MINIMAL:
                if fuzzy_duplicate(text, [existing.text], 0.9):
                    return True
        return False

    def _find_context_links(self, text: str,
                            plan_refs: list[str]) -> list[str]:
        """Поиск контекстных связей с существующими зёрнами."""
        ctx = list(plan_refs)
        words = set(text.lower().split())
        for g in self._grains[-10:]:  # последние 10 зёрен
            gw = set(g.text.lower().split())
            overlap = len(words & gw)
            if overlap >= 3 and g.grain_id not in ctx:
                ctx.append(g.grain_id)
        return ctx[:5]

    def _assign_fractal(self, grain: Grain) -> None:
        """Фрактальная иерархия (balanced/full)."""
        if not self._grains:
            return
        # Последнее зерно с тем же scope или plan_task — возможный parent
        for g in reversed(self._grains[:-1]):
            if g.scope == grain.scope or (
                g.plan_task_refs and grain.plan_task_refs
                and set(g.plan_task_refs) & set(grain.plan_task_refs)
            ):
                grain.fractal_parent = g.grain_id
                g.fractal_children.append(grain.grain_id)
                return

    def _update_metrics(self, elapsed_ms: float) -> None:
        """Обновление метрик."""
        m = self._metrics
        m.grain_count = len(self._grains)
        # unique по checksum
        unique = set(g.checksum for g in self._grains)
        m.unique_grain_count = len(unique)
        m.duplicate_rate = (m.grain_count - m.unique_grain_count) / max(m.grain_count, 1)
        # connections
        conn = sum(1 for g in self._grains if g.context_ids or g.fractal_parent)
        m.connection_count = conn
        m.orphan_ratio = (m.grain_count - conn) / max(m.grain_count, 1)
        # fractal depth
        depths = []
        for g in self._grains:
            d = 0
            p = g.fractal_parent
            while p:
                d += 1
                parent = next((x for x in self._grains if x.grain_id == p), None)
                p = parent.fractal_parent if parent else None
                if d > 20:
                    break
            depths.append(d)
        m.fractal_max_depth = max(depths) if depths else 0
        # warnings
        if m.orphan_ratio > 0.5:
            m.warnings.append(f"HIGH_ORPHAN: {m.orphan_ratio:.0%}")
        if m.duplicate_rate > 0.15:
            m.warnings.append(f"HIGH_DUPLICATE: {m.duplicate_rate:.0%}")


# ===========================================================================
# 4. VARIANTS FACTORY
# ===========================================================================
def create_extractor(level: int) -> GrainExtractor:
    """Создать экстрактор по уровню объекта.

    Уровни:
        0 (leaf)     → minimal
        1 (task)     → balanced
        2 (step)     → balanced
        3 (branch)   → full
        4 (root)     → full
    """
    variant = GrainExtractor.select_variant(level)
    return GrainExtractor(variant=variant)


# ===========================================================================
# 5. CLI
# ===========================================================================
def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="Grain extractor")
    p.add_argument("text", nargs="?", help="Text to extract grains from")
    p.add_argument("--variant", choices=["minimal", "balanced", "full"],
                   default="balanced")
    p.add_argument("--level", type=int, default=2,
                   help="Object level (0=leaf..4=root), overrides variant")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    variant = args.variant
    if args.level is not None and not args.variant:
        variant = GrainExtractor.select_variant(args.level)

    extractor = GrainExtractor(variant=variant)
    text = args.text or sys.stdin.read()

    grains = extractor.extract(text, source="ai")

    if args.json:
        print(json.dumps({
            "variant": variant,
            "grains": [g.to_dict() for g in grains],
            "metrics": asdict(extractor.metrics),
        }, ensure_ascii=False, indent=2))
    else:
        print(f"Variant: {variant}")
        print(f"Grains:  {len(grains)}")
        for g in grains:
            print(f"  [{g.type.value:12}] {g.text[:80]}...")
        print()
        m = extractor.metrics
        print(f"Metrics: count={m.grain_count} unique={m.unique_grain_count} "
              f"orphan={m.orphan_ratio:.0%} depth={m.fractal_max_depth}")
        for w in m.warnings:
            print(f"  WARN: {w}")

    return 0 if not extractor.metrics.warnings else 1


if __name__ == "__main__":
    import sys
    from dataclasses import asdict
    sys.exit(main())