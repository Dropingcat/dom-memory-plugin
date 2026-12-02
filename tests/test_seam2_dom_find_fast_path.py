"""Seam №2: S6 → dom_find — FAST_PATH reason codes на существующем BM25-фильтре.

Чистая функция над dom_find (фильтр сущности, уже есть) + fast_path_route (S6, детерминированный).
0 LLM, 0 хранилищ (I6/§1.4: не второй источник истины — результат dict, не таблица маршрутов).
RED → GREEN → REFACTOR.
"""
import glob
import inspect
import os
import re

import pytest
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SCOPE = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}


def _hash(text):
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def test_seam2_reject_duplicate_by_exact_hash_and_by_store_ref():
    """RED→GREEN: известный content_hash ИЛИ store_ref → REJECT_DUPLICATE (§2.4[3]: не «удалить», адрес остаётся)."""
    from dom_memory import dom_find_fast_path
    dup_text = "Блок Q стоит между потребностью в знании и его доставкой"
    known = {_hash(dup_text), "unit://GL-1/L-MEM/P-DIST"}  # hash + store_ref оба известны
    for cand in ({"text": dup_text, "scope": SCOPE},
                 {"text": dup_text, "store_ref": "unit://GL-1/L-MEM/P-DIST", "scope": SCOPE}):
        out = dom_find_fast_path("потребность в знании", SCOPE, known, [cand])
        r = out["routes"][0]
        assert r["reason_code"] == "REJECT_DUPLICATE"
        assert "routes" in out and r["unit_ref"].startswith("unit://GL-1/L-MEM/P-DIST")


def test_seam2_scope_mismatch_blocked_not_semantic():
    """RED→GREEN: scope кандидата ≠ объявленного → BLOCK_SCOPE (детерминированное правило, не «семантика»)."""
    from dom_memory import dom_find_fast_path
    cand = {"text": "Другая линия", "scope": {"grandline": "GL-9", "line": "L-OTHER", "pipeline": "P-OTHER"}}
    out = dom_find_fast_path("потребность", SCOPE, set(), [cand])
    assert out["routes"][0]["reason_code"] == "BLOCK_SCOPE"


def test_seam2_empty_no_evidence_defer_not_silence():
    """RED→GREEN: пустое содержание без evidence_refs → DEFER_MISSING_CONTEXT с reason_code (§1: не молчание)."""
    from dom_memory import dom_find_fast_path
    cand = {"text": "", "evidence_refs": [], "scope": SCOPE}
    out = dom_find_fast_path("q", SCOPE, set(), [cand])
    r = out["routes"][0]
    assert r["reason_code"] == "DEFER_MISSING_CONTEXT" and r["reason_code"] is not None


def test_seam2_select_plain_candidate():
    """RED→GREEN: не дубликат, scope совпал, содержание есть → SELECT; 50 кандидатов детерминированы."""
    from dom_memory import dom_find_fast_path
    cand = {"text": "UnitRef не содержит normalized_text, оценок и содержания", "scope": SCOPE}
    out = dom_find_fast_path("unitref содержание", SCOPE, set(), [cand])
    assert out["routes"][0]["reason_code"] == "SELECT"
    # детерминизм M4: повторный вызов — тот же reason_code
    out2 = dom_find_fast_path("unitref содержание", SCOPE, set(), [cand])
    assert out["routes"][0]["reason_code"] == out2["routes"][0]["reason_code"]


def test_seam2_fifty_deterministic_and_zero_llm_zero_stores():
    """RED→GREEN: 50 кандидатов — все имеют reason_code ∈ 4 кодов (100%), 0 LLM-маркеров в теле, дельта хранилищ 0."""
    import hashlib
    from dom_memory import dom_find_fast_path
    texts = ["Блок Q стоит между потребностью в знании и его доставкой",
             "UnitRef не содержит normalized_text, оценок и содержания",
             "Сигнал заслуживает статуса отдельной единицы, только если проходит пять тестов",
             "Каждая трансмутация проходит через существующий decision matrix",
             "Retire убирает единицу из активной инъекции и поиска по умолчанию",
             "Агрегация не повышает доказательность",
             "Кросс-масштабная экстраполяция — гипотеза",
             "Ответ действителен только на объявленном масштабе",
             "Нельзя ответить на интервенционный вопрос ассоциативными данными молча",
             "QueryAnswer — эфемерный объект сессии"]
    cands = [{"text": t, "scope": SCOPE} for t in texts * 5]  # 50
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    out = dom_find_fast_path("потребность в знании", SCOPE, set(), cands)
    codes = {"SELECT", "REJECT_DUPLICATE", "DEFER_MISSING_CONTEXT", "BLOCK_SCOPE"}
    assert all(r["reason_code"] in codes for r in out["routes"])  # M4: 100%
    assert len(out["routes"]) == 50
    src = inspect.getsource(dom_find_fast_path)
    body = re.sub(r'""".*?"""', "", src, flags=re.DOTALL).lower()
    assert not any(m in body for m in ("openai", ".generate(", "model(", "chat(", "completion", "invoke("))
    after = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    assert len(after - before) == 0
