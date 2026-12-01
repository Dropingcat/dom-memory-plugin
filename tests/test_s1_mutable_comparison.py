"""Фаза 0 спеки сравнения S1↔мутабельный выбор: RED-гейт на 20 пометках + GREEN-доказательство на фикстуре.

RED (честный): сравнение отказывается без 20 пометок «мы с тобой» (ComparisonGateError) — до ревью не запускается.
GREEN (фикстура tests/../marks-s1-20.json — тест-дубль, на ревью заменяется реальными пометками):
s1_determinism_proof (R3б: тот же unit_ref → тот же reason_code), mutable_select (R3в: 0 LLM-маркеров вызова в теле),
agreement (R3а: доля согласия — число, не «хорошо»), generation_receipt (R4: append-only, 0 записей в хранилища — R5).
0 LLM, 0 хранилищ. Не обучение — гейт + базис.
"""
import os
import re

import pytest

import s1_mutable_compare as cmp
from dom_memory import UnitRef


FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "docs", "superpowers", "plans", "marks-s1-20.json")
ABSENT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "marks-nonexistent.json")


def test_red_gate_refuses_without_20_marks():
    """RED: без файла пометок (или <20 / мусор) — ComparisionGateError, не «тихо сравниваем». Гейт из seed §5."""
    with pytest.raises(cmp.ComparisonGateError):
        cmp.load_marks(ABSENT)  # файла нет → отказ (R1/R2)
    with pytest.raises(cmp.ComparisonGateError):
        cmp.load_marks(FIXTURE[: -len("marks-s1-20.json")] + "marks-bad.json")  # мусор/отсутствие — тоже отказ


def test_green_fixture_20_marks_loads():
    marks = cmp.load_marks(FIXTURE)
    assert len(marks) == 20  # R1: ровно 20 пометок


def test_r3b_s1_determinism_same_unit_same_reason():
    from tests.test_unitref import EXAMPLES
    proof = cmp.s1_determinism_proof(EXAMPLES)
    assert proof["deterministic"] is True and proof["mismatches"] == 0  # M4-механика
    assert proof["unique_unit_refs"] >= 1


def test_r3v_mutable_select_zero_llm():
    import inspect
    src = inspect.getsource(cmp.mutable_select)
    body = re.sub(r'""".*?"""', "", src, flags=re.DOTALL).lower()
    assert not any(m in body for m in ("openai", ".generate(", "model(", "chat(", "completion", "invoke(", "llm("))
    cands = [{"unit_id": f"U-{i}", "reason_code": "ATOMIC" if i in (0, 3) else "NOT_ATOMIC"} for i in range(5)]
    g0 = cmp.mutable_select("text", cands, 0)
    g1 = cmp.mutable_select("text", cands, 1)
    assert g0["reason_code"] == "SELECT_BY_ATOMIC_FREQ" and g0["picked_unit_id"] == "U-0"
    assert g1["picked_unit_id"] == "U-3"  # последний ATOMIC (0,3 → последний 3)
    assert g0["rule"] != g1["rule"]  # мутация = смена правила, детерминированная


def test_r3a_agreement_share_is_number():
    marks = {f"unit://GL-1/L-MEM/P-DIST/R0/a{i}": f"U-{i}" for i in range(1, 21)}
    sels = [{"unit_ref": f"unit://GL-1/L-MEM/P-DIST/R0/a{i}", "picked_unit_id": f"U-{i}"} for i in range(1, 21)]
    sels[3]["picked_unit_id"] = "U-99"  # одна несовпавшая пометка
    ag = cmp.agreement(marks, sels)
    assert ag["share"] == pytest.approx(19 / 20)  # доля — число, не «хорошо»


def test_r4_receipt_append_only_and_r5_zero_stores():
    import glob
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    r0 = cmp.generation_receipt(0, "first_atomic", ["unit:20examples"], "CD:gen0")
    r1 = cmp.generation_receipt(1, "last_atomic", ["unit:20examples"], "CD:gen1")
    assert r1["generation"] == 1 and r1["rule"] == "last_atomic" and r1["derived_from"] == ["unit:20examples"]
    assert r1["decision_id"] == "CD:gen1" and "rule_content_hash" in r1  # §6.5: id-строка, не текст
    second = cmp.generation_receipt(0, "first_atomic", ["unit:20examples"], "CD:gen0")  # дубль — не пишется
    after = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    assert len(after - before) == 0  # R5: 0 записей в хранилища (receipt — generations.log под docs/)
    logp = os.path.join(os.path.dirname(cmp.MARKS_PATH), "generations.log")
    lines = open(logp, encoding="utf-8").read().splitlines()
    assert lines[0].count('"generation": 0') >= 1 and lines[-1].count('"generation": 1') == 1  # append-only
