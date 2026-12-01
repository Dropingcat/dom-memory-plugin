"""S6 — FAST_PATH reason codes: 50 кандидатов, 0 LLM, 100% reason_code (M4).

RED → GREEN → REFACTOR. 0 LLM. Не «семантика», не SLM_BATCH, не FRONTIER.
ISRL §5.1: exact hash + scope match + BM25/n-gram + reason codes.
"""
import pytest
import sys
import os
import hashlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dom_memory import UnitRef, fast_path_route, FAST_PATH_REASON_CODES  # type: ignore
def _make_candidates() -> list[dict]:
    texts = [
        "Теория в целом поддерживает направление CDE, но с существенной оговоркой",  # 0: дубликат-по-хэшу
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
        "Дистилляция без target_purpose — разрушительно краткая",
        "Defer — не провал, а исход с reason_code",
        "Молчание «почему не извлекли» — само по себе нарушение",
        "generalize без counterexamples.searched → pattern из единичного наблюдения",
        "Retire ≠ удаление: hash-chained ledger append-only",
        "Information Bottleneck: качество сжатия зависит от target function",
        "Rate-Distortion: единственный оптимальный код не существует",
        "Неравенство обработки данных: I(X;Y) ≤ I(X;Z)",
        "Value of Information: VOI = ExpectedLoss_without − ExpectedLoss_with",
        "NetVOI = VOI − Cost_research",
        "Нельзя использовать один порог уверенности для всех операций",
        "Capture — низкая уверенность достаточна; Admit — выше; Injection — ещё выше",
        "FAST_PATH — единственный, кто отдаётся в полгода",
        "SLM_BATCH — не бесплатный фильтр: latency, токены, ретраи",
        "FRONTIER — только при конфликте с инвариантом / multi-Line / необратимом изменении",
        "Всё в SLM = второй оркестратор (прямой запрет ISRL §0)",
        "RoutingHeader: observed metadata only, каждое производное поле с derived_from",
        "causal_status: hypothesis — производное поле, не факт",
        "RouteDecision ≠ CausalDecision: два ref, два reason_code",
        "ACCEPT в память + NOT_SELECTED для контекста — два вердикта",
        "Не «не показали сейчас = знание плохое»",
        "capsule: не «качество извлечения», а проверяемость контура",
        "Метрика — не «сколько defer», а «покрытие reason_code»",
        "M1: atomicity_violation_rate ≤5%, не «единицы атомарны»",
        "M4: fast_path_determinism 100%, не recall/precision BM25",
        "I5: 0 отдельных RouteDecision-хранилищ, не «маршрут быстрее»",
        "Порядок S1→S7→P1–P6→M1–M6 — обязательный, не «лучше/хуже»",
        "Нарушение порядка = «извлекли, но не знаем почему» = второй источник истины",
        "S1 без S7 — RouteDecision некуда положить (I5 провален, даже при M5=100%)",
        "Тест, прошедший до реализации, ничего не доказывает (TDD §1)",
    ]
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    return [{"text": t, "scope": scope} for t in texts]


CANDIDATES = _make_candidates()
KNOWN_HASHES = {hashlib.sha256(CANDIDATES[0]["text"].encode("utf-8")).hexdigest()[:16]}  # 0 — дубликат


# ── M4: каждый FAST_PATH-ответ имеет reason_code ∈ 4 кодов ──
def test_fast_path_reason_codes_deterministic():
    """RED: FAST_PATH детерминирован — тот же кандидат → тот же reason_code.
    50 кандидатов, 0 LLM. Порог: 100% reason_code (M4)."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    first_codes = {}
    for cand in CANDIDATES:
        r1 = fast_path_route(cand, KNOWN_HASHES, scope)
        r2 = fast_path_route(cand, KNOWN_HASHES, scope)  # повтор — тот же код
        assert r1["reason_code"] in FAST_PATH_REASON_CODES
        assert r1["reason_code"] == r2["reason_code"]  # детерминизм
        assert r1["lane"] == "FAST_PATH"
        first_codes[cand["text"]] = r1["reason_code"]
    # M4: 100% reason_code (все 50 — не пустые, из 4 кодов)
    assert all(c in FAST_PATH_REASON_CODES for c in first_codes.values())


# ── REJECT_DUPLICATE: exact hash уже известен ──
def test_fast_path_reject_duplicate_exact_hash():
    """RED: exact hash в known_hashes → REJECT_DUPLICATE (не «семантика»)."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    dup = {"text": CANDIDATES[0]["text"], "scope": scope}  # тот же текст → тот же hash
    result = fast_path_route(dup, KNOWN_HASHES, scope)
    assert result["reason_code"] == "REJECT_DUPLICATE"


# ── BLOCK_SCOPE: scope не совпадает ──
def test_fast_path_block_scope_mismatch():
    """RED: scope кандидата ≠ объявленного → BLOCK_SCOPE."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    other_scope = {"grandline": "GL-9", "line": "L-OTHER", "pipeline": "P-OTHER"}
    cand = {"text": "Блок Q стоит между потребностью в знании и его доставкой", "scope": other_scope}
    result = fast_path_route(cand, KNOWN_HASHES, scope)
    assert result["reason_code"] == "BLOCK_SCOPE"


# ── DEFER_MISSING_CONTEXT: нет evidence_refs и пустой текст ──
def test_fast_path_defer_missing_context():
    """RED: пустое содержание + нет evidence_refs → DEFER_MISSING_CONTEXT (defer с reason_code, не молчание)."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    cand = {"text": "", "evidence_refs": [], "scope": scope}
    result = fast_path_route(cand, KNOWN_HASHES, scope)
    assert result["reason_code"] == "DEFER_MISSING_CONTEXT"


# ── SELECT: не дубликат, scope совпал, содержание есть ──
def test_fast_path_select():
    """RED: не дубликат + scope совпал + содержание непустое → SELECT."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    cand = {"text": "UnitRef не содержит normalized_text, оценок и содержания", "scope": scope}
    result = fast_path_route(cand, KNOWN_HASHES, scope)
    assert result["reason_code"] == "SELECT"


# ── 0 LLM: fast_path_route не содержит LLM-вызовов (структурный факт) ──
def test_fast_path_zero_llm():
    """RED: fast_path_route не вызывает LLM (ISRL §5.1 — детерминированный маршрут).
    Проверка тела функции без docstring: 0 LLM-маркеров вызова (не «не вызвали», а «не содержит»)."""
    import inspect, re
    src = inspect.getsource(fast_path_route)
    # убрать docstring — он может содержать слово «llm» в описании (не вызов)
    body = re.sub(r'""".*?"""', "", src, flags=re.DOTALL)
    body_lower = body.lower()
    # маркеры фактического LLM-вызова (не слово в комментарии/докстринге)
    call_markers = ("openai", ".generate(", "model(", "chat(", "completion", "invoke(", "llm(")
    assert not any(m in body_lower for m in call_markers)
