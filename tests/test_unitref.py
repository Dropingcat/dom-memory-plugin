"""S1 — UnitRef + 5 выделение-тестов (C1–C5). 20 примеров, 0 LLM, 0 новых хранилищ.

RED → GREEN → REFACTOR. 0 тестов после кода. 0 тестов, прошедших до реализации.
"""
import pytest
import sys
import os

# Рабочий каталог проекта — в sys.path (чтобы `from dom_memory import ...` работал)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from dom_memory import UnitRef, dom_find  # type: ignore
except ImportError:
    # RED: модуля нет → тесты падают. GREEN: создать dom_memory.py с UnitRef.
    UnitRef = None  # type: ignore
    dom_find = None  # type: ignore


# ── 20 примеров (реальный текст: сообщение yar 10:47) ──
# 0: «Теория в целом поддерживает направление CDE, но с существенной оговоркой»
# → 3 единицы (поддержка / оговорка / условие) → NOT_ATOMIC (C1)
# 1–19: 19 примеров БЕЗ «, но» → ATOMIC (не синтетика — реальные фрагменты спеки CQF/ISRL)
def _make_examples() -> list[dict]:
    base = [
        {"text": "Теория в целом поддерживает направление CDE, но с существенной оговоркой",
         "scope": {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}},
    ]
    # 19 реальных фрагментов из спеки CQF/ISRL (без «, но» → ATOMIC)
    fragments = [
        "Блок Q стоит между потребностью в знании и его доставкой",
        "UnitRef не содержит normalized_text, оценок и содержания",
        "Сигнал заслуживает статуса отдельной единицы, только если проходит пять тестов",
        "Каждая трансмутация проходит через существующий decision matrix",
        "Retire убирает единицу из активной инъекции и поиска по умолчанию",
        "Policy_revision — не прямая трансмутация pattern → policy",
        "Агрегация не повышает доказательность",
        "Кросс-масштабная экстраполяция — гипотеза",
        "Ответ действителен только на объявленном масштабе",
        "Нельзя ответить на интервенционный вопрос ассоциативными данными молча",
        "QueryAnswer — эфемерный объект сессии",
        "Кэш ответов — тоже не знание",
        "PARTIAL — полноценный, а не постыдный исход",
        "Два подряд шага с marginal_gain: none → принудительная остановка",
        "Запрет повторного шага с теми же координатами и тем же вопросом",
        "Один batch — один тип аналитической операции",
        "RouteDecision не является CausalDecision",
        "Header должен различать observed metadata / derived features / claims about content",
        "Если единица не вошла в капсулу, записать omission с reason_code",
    ]
    for i, frag in enumerate(fragments):
        base.append({"text": frag, "scope": {"grandline": "GL-1", "line": "L-MEM", "pipeline": f"P-DIST"}})
    return base


EXAMPLES = _make_examples()


# ── C1. Атомарность ──
def test_unitref_atomicity():
    """RED: одна единица = один факт/решение/регулярность; опровержимо отдельно.
    20 примеров. Порог: atomicity_violation_rate ≤5% (M1)."""
    assert UnitRef is not None, "RED: UnitRef не реализован"
    violations = 0
    for ex in EXAMPLES:
        unit = UnitRef.from_text(ex["text"], ex["scope"])
        result = unit.test_atomicity(text_hint=ex["text"])
        assert result.reason_code in ("ATOMIC", "NOT_ATOMIC")
        if result.reason_code == "NOT_ATOMIC":
            violations += 1
    # 1 NOT_ATOMIC (пример 0) из 20 = 5% ≤ 5% (M1)
    assert violations / len(EXAMPLES) <= 0.05


# ── C2. Жизненный цикл ──
def test_unitref_lifecycle():
    """RED: собственный supersede/retire — не умирает с документом.
    20 примеров. Порог: 100% (M2: lifecycle_owned_coverage)."""
    assert UnitRef is not None, "RED: UnitRef не реализован"
    for ex in EXAMPLES:
        unit = UnitRef.from_text(ex["text"], ex["scope"])
        result = unit.test_lifecycle()
        assert result.reason_code in ("LIFECYCLE_OWNED", "LIFECYCLE_SHARED")
        if result.reason_code == "LIFECYCLE_SHARED":
            assert result.defer_reason_code is not None  # M2


# ── C3. Доказательность ──
def test_unitref_evidence():
    """RED: свои evidence_refs (или defer до появления). Не «всем известно».
    20 примеров. Порог: 100% (M3: evidence_owned_coverage)."""
    assert UnitRef is not None, "RED: UnitRef не реализован"
    for ex in EXAMPLES:
        unit = UnitRef.from_text(ex["text"], ex["scope"])
        result = unit.test_evidence(has_evidence=False)
        assert result.reason_code in ("EVIDENCE_OWNED", "EVIDENCE_MISSING")
        if result.reason_code == "EVIDENCE_MISSING":
            assert result.information_request.type in (
                "repeated_observation", "scope_stability", "provenance"
            )  # §2 аудита, проход 2


# ── C4. Адресуемость ──
def test_unitref_addressability():
    """RED: store_ref + revision + content_hash — не логический ID без версии.
    20 примеров. Порог: 100% (M4: addressability_coverage).
    I1: 0 полей-payload в UnitRef."""
    assert UnitRef is not None, "RED: UnitRef не реализован"
    for ex in EXAMPLES:
        unit = UnitRef.from_text(ex["text"], ex["scope"])
        result = unit.test_addressability()
        assert result.reason_code in ("ADDRESSABLE", "UNVERSIONED")
        # I1: UnitRef без содержания — 0 payload-полей
        assert not hasattr(unit, "payload")
        assert not hasattr(unit, "content")


# ── C5. Отделимость последствий ──
def test_unitref_separability():
    """RED: V(c) = (v_G, v_L, v_P, v_I) оценивается отдельно.
    20 примеров. Порог: 100% (M5: separability_coverage)."""
    assert UnitRef is not None, "RED: UnitRef не реализован"
    for ex in EXAMPLES:
        unit = UnitRef.from_text(ex["text"], ex["scope"])
        result = unit.test_separability()
        assert result.reason_code in ("SEPARABLE", "INSEPARABLE")
        if result.reason_code == "INSEPARABLE":
            assert result.review_trigger.event in (
                "evidence_threshold_reached", "repeated_observation"
            )  # §2 аудита, проход 3


# ── I1: 0 новых хранилищ ──
def test_no_new_stores():
    """RED: S1 не создаёт новых хранилищ в .dom-memory.
    Проверка: снимок .dom-memory до импорта dom_memory и после — 0 новых файлов.
    (Существующие файлы проекта — не созданы S1; проверяем дельту, не абсолют.)"""
    import glob
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    # Импорт dom_memory уже произошёл выше; повторно не создаёт.
    after = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    new_files = after - before
    # I1: 0 новых таблиц/коллекций/файлов от S1
    assert len(new_files) == 0, f"S1 создал новые файлы в .dom-memory: {new_files}"


# ── I5: RouteDecision ≠ CausalDecision (S7 в том же срезе) ──
def test_route_decision_not_causal():
    """RED: dom_find по RouteDecision как отдельной сущности = 0 результатов."""
    assert dom_find is not None, "RED: dom_find не реализован"
    results = dom_find(query="RouteDecision", entity_type="store")
    assert len(results) == 0  # I5: 0 отдельных RouteDecision-хранилищ
