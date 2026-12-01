"""S1↔мутабельный эволюционный выбор единиц — спека сравнения (фаза 0: гейт + базис, не обучение).

Гейт-файл: docs/superpowers/plans/marks-s1-20.json — 20 пометок «мы с тобой» {unit_ref → picked unit_id},
совместный сигнал человека+агента. Без него сравнение отказывается (ComparisonGateError) — это RED:
нет 20 пометок → сравнивать нечем (гейт из seed-файла §5). Fixture в репо — тестовый дубль
для GREEN-доказательства (детерминизм S1 + политика + receipt); на ревью заменяется реальными пометками.

Правила сравнения (пороги, не «качество») — что происходит при нарушении:
R1. Тот же минимальный объект: 1 единица, те же 20 примеров (tests/test_unitref.EXAMPLES). Нарушение → отказ гейта.
R2. Сигнал — наша пометка (unit_ref → unit_id), НЕ LLM-вердикт «полезно». Нарушение → сравнение не запускается
   (анти-метрика S1: reason_code не измеряет полезность — у мутабельного тоже не должно).
R3. Метрики проверяемые: (а) согласие мутабельного выбора с пометками (доля); (б) детерминизм S1
   (тот же unit_ref → тот же reason_code — M4-механика); (в) 0 LLM-маркеров вызова в обоих контурах фазы сравнения
   (структурный тест). Нарушение (в) → RED «сравнение некорректно: правило против мнения».
R4. Поколения политики append-only с receipt (derived_from + decision_id, как S4/S5): мутация политики = изменение
   правила выбора с reason_code, не «переиндексация». Нарушение → receipt не пишется, поколение отклонено (T1/T4).
R5. Не второй источник истины: поколения политики — под .superpowers/sdd (не .dom-memory), 0 записей в хранилища
   (I1: дельта .dom-memory = 0 — тест).

0 LLM. 0 хранилищ. «Потом»-спека: RED-гейт на 20 пометках, не реализация обучения.
"""
from __future__ import annotations
import hashlib
import json
import os
import re


MARKS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "docs", "superpowers", "plans", "marks-s1-20.json")


class ComparisonGateError(Exception):
    """RED-гейт: нет 20 пометок (R1/R2) — сравнивать нечем. Не «ошибка данных», а отсутствие сигнала."""


def load_marks(path: str = MARKS_PATH) -> dict:
    """R1/R2: 20 пометок «мы с тобой»: {unit_ref: picked_unit_id} (строки). Отсутствие/<20/мусор → ComparisonGateError."""
    if not os.path.exists(path):
        raise ComparisonGateError(f"marks file absent: {path} — 20 пометок «мы с тобой» не зафиксированы (R1/R2)")
    marks = json.load(open(path, encoding="utf-8"))
    if not isinstance(marks, dict) or len(marks) < 20:
        raise ComparisonGateError(f"marks {len(marks) if isinstance(marks, dict) else 0}/20 (R1)")
    for k, v in marks.items():
        if not isinstance(k, str) or not isinstance(v, str) or not k or not v:
            raise ComparisonGateError(f"mark {k!r}→{v!r} не строка unit_ref→unit_id (R2)")
    return marks


def s1_determinism_proof(unit_texts_scopes) -> dict:
    """R3(б): тот же unit_ref → тот же reason_code (M4-механика, не «точность»)."""
    from dom_memory import UnitRef
    codes = {}
    for ex in unit_texts_scopes:
        u = UnitRef.from_text(ex["text"], ex["scope"])
        rc = u.test_atomicity(text_hint=ex["text"]).reason_code
        codes.setdefault(u.store_ref, []).append(rc)
    mismatches = sum(1 for rs in codes.values() if len(set(rs)) != 1)
    return {"unique_unit_refs": len(codes), "mismatches": mismatches, "deterministic": mismatches == 0}


def _llm_free(body: str) -> bool:
    body = re.sub(r'""".*?"""', "", body, flags=re.DOTALL).lower()
    return not any(m in body for m in ("openai", ".generate(", "model(", "chat(", "completion", "invoke(", "llm("))


def mutable_select(text: str, candidates: list, generation: int) -> dict:
    """Мутабельная политика выбора (детерминированная, 0 LLM — R3(в)): frequency-правило по reason_code S1
    на тех же примерах: поколение 0 → первый ATOMIC, поколение 1 → последний ATOMIC.
    Мутация = детерминированное правило смены выбора с reason_code (R4), не обучение LLM."""
    if not candidates:
        return {"picked_unit_id": None, "reason_code": "EMPTY_CANDIDATES", "generation": generation}
    atomic = [c for c in candidates if c.get("reason_code") == "ATOMIC"]
    pool = atomic if atomic else candidates
    idx = 0 if generation % 2 == 0 else len(pool) - 1
    pick = pool[idx]
    return {"picked_unit_id": pick["unit_id"], "reason_code": "SELECT_BY_ATOMIC_FREQ", "generation": generation,
            "rule": "first_atomic" if generation % 2 == 0 else "last_atomic"}


def agreement(marks: dict, selections: list) -> dict:
    """R3(а): доля согласия мутабельного выбора с пометками (порог — число, не «хорошо»)."""
    agreed = sum(1 for s in selections if s.get("picked_unit_id") == marks.get(s.get("unit_ref")))
    return {"agreed": agreed, "total": len(selections), "share": agreed / len(selections) if selections else 0.0}


def generation_receipt(generation: int, rule: str, derived_from: list, decision_id: str) -> dict:
    """R4: поколение политики = receipt, append-only log (.superpowers/.../generations.log), 0 записей в хранилища (R5).
    derived_from ко всем источникам (T1), decision_id ведёт к решению (I4), hash правила — не текст вместо id (§6.5)."""
    rec = {"generation": generation, "rule": rule, "derived_from": list(derived_from),
           "decision_id": decision_id, "rule_content_hash": hashlib.sha256(rule.encode()).hexdigest()[:16]}
    logp = os.path.join(os.path.dirname(MARKS_PATH), "generations.log")
    line = json.dumps(rec, sort_keys=True, ensure_ascii=False) + "\n"
    if os.path.exists(logp) and line in open(logp, encoding="utf-8").read():
        return rec  # append-only: дубль не пишется (T1 — не плодим)
    open(logp, "a", encoding="utf-8").write(line)
    return rec
