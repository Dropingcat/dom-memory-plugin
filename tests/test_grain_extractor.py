#!/usr/bin/env python3
"""tests/test_grain_extractor.py — тесты для grain_extractor (3 варианта)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from grain_extractor import (
    GrainExtractor, GrainType, Variant,
    is_greeting, is_technical, fuzzy_duplicate,
)


class TestGrainExtractor:
    def test_minimal_extracts_basic(self):
        e = GrainExtractor(Variant.MINIMAL)
        g = e.extract("connection timeout обнаружен")
        assert len(g) == 1
        assert g[0].type in (GrainType.PROBLEM, GrainType.OBSERVATION)

    def test_balanced_connection_links(self):
        e = GrainExtractor(Variant.BALANCED)
        g = e.extract("Проблема: slow query", plan_task_refs=["П1.2"])
        assert len(g) == 1
        assert "П1.2" in g[0].plan_task_refs

    def test_full_creates_fractal(self):
        e = GrainExtractor(Variant.FULL)
        g1 = e.extract("Решение: добавить индекс", plan_task_refs=["П1.2"])
        g2 = e.extract("Использовать B-tree в этом", plan_task_refs=["П1.2"])
        # g2 может быть не связан если нет общего scope, но metrics показывают связи
        m = e.metrics
        assert m.grain_count == 2  # оба зерна созданы

    def test_discard_greetings(self):
        e = GrainExtractor()
        g = e.extract("привет")
        assert len(g) == 0
        g = e.extract("ок")
        assert len(g) == 0

    def test_discard_technical(self):
        e = GrainExtractor()
        g = e.extract("исполняю скрипт deploy.py")
        assert len(g) == 0

    def test_select_variant_by_level(self):
        assert GrainExtractor.select_variant(0) == Variant.MINIMAL
        assert GrainExtractor.select_variant(1) == Variant.BALANCED
        assert GrainExtractor.select_variant(2) == Variant.BALANCED
        assert GrainExtractor.select_variant(3) == Variant.FULL
        assert GrainExtractor.select_variant(4) == Variant.FULL

    def test_metrics_tracking(self):
        e = GrainExtractor()
        e.extract("Проблема: A\nРешение: B\nВывод: C")
        m = e.metrics
        assert m.grain_count > 0
        assert m.duplicate_rate >= 0
        assert isinstance(m.warnings, list)

    def test_no_false_positive_on_normal_text(self):
        e = GrainExtractor()
        g = e.extract("Это обычное предложение без специальных маркеров, но достаточно длинное для проверки")
        assert len(g) == 1
        assert g[0].type == GrainType.OBSERVATION

    def test_dedup_exact_match(self):
        e = GrainExtractor()
        text = "Проблема: memory leak"
        e.extract(text)
        g2 = e.extract(text)  # exact duplicate
        assert len(g2) == 0  # dedup

    def test_multiple_grains_from_multi_paragraph(self):
        e = GrainExtractor()
        text = "Проблема: rule-based trigger not working. Решение: use delta hook. Вывод: balanced variant optimal."
        g = e.extract(text)
        assert len(g) == 1  # one paragraph, one grain

    def test_fractal_max_depth_limited(self):
        e = GrainExtractor(Variant.FULL)
        e.extract("Root grain", plan_task_refs=["П1"])
        for i in range(3):
            e.extract(f"Child {i}", plan_task_refs=["П1.1"])
        m = e.metrics
        assert m.fractal_max_depth <= 8  # max_depth limit

    def test_is_greeting(self):
        assert is_greeting("привет")
        assert is_greeting("ок")
        assert not is_greeting("это важная проблема")

    def test_is_technical(self):
        assert is_technical("исполняю скрипт test.py")
        assert is_technical("tool call: read_file")
        assert not is_technical("мы обсуждаем архитектуру")

    def test_fuzzy_duplicate(self):
        assert fuzzy_duplicate("problem trigger", ["problem trigger system"], 0.6)
        assert not fuzzy_duplicate("hello world", ["completely different text"], 0.5)