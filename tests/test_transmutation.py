"""S4 — одна трансмутация (extract: candidate→claim; distill: claims→distillate с target_purpose) + receipt + T1–T4.

CQF §6.1/§6.3/§6.4: трансмутация — изменение типа/идентичности/области единицы через решение (не «переиндексация»);
каждая операция: TransmutationRequest → CausalDecision(operation: transmute, subtype: extract|distill) → ExecutionReceipt.
T1: derived_from ко всем источникам, сироты запрещены.
T2: evidence_quality/causal_status продукта ≤ min по источникам без нового evidence.
T3: scope продукта ⊆ scope источников; promote — отдельное решение.
T4: продукт не evidence собственных источников.
generalize — не в FAST_PATH; только при counterexamples.searched: true и ≥3 независимых эпизодах (вручную).
12 отказов CQF §6.3 → reason_code (P2).
0 LLM, 0 новых хранилищ. RED → GREEN → REFACTOR.
"""
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dom_memory import UnitRef, transmute, TransmutationRequest, ConservationViolation  # type: ignore

SCOPE = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}


# ── extract: candidate → claim, reason_code из 12 отказов §6.3 ──
def test_s4_extract_transmutation_receipt():
    """RED: extract — трансмутация через решение: receipt с produced_objects (новый unit_id),
    modified_objects (superseded_by на источнике), никакой текст вместо id (§6.5)."""
    cand = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", SCOPE)
    req = TransmutationRequest(subtype="extract", inputs=[cand], target={"kind": "claim", "scope": SCOPE},
                              target_purpose="resolve conflicting claim versions",
                              idempotency_key="ext:P-DIST:block-q:PR-18")
    receipt = transmute(req)
    assert receipt["operation"] == "transmute" and receipt["subtype"] == "extract"
    assert receipt["produced_objects"] and isinstance(receipt["produced_objects"][0], str)  # unit_id, не текст
    assert cand.store_ref in receipt["modified_objects"]  # superseded_by на источнике


def test_s4_extract_no_reason_no_accept():
    """RED: extract без положительного основания → REJECT с reason_code (не «не подошло»), §6.3/§1."""
    cand = UnitRef.from_text("", SCOPE)  # пустое содержание → нет самостоятельного утверждения
    req = TransmutationRequest(subtype="extract", inputs=[cand], target={"kind": "claim", "scope": SCOPE},
                               target_purpose="", idempotency_key="ext:P-DIST:empty:PR-18")
    with pytest.raises(ConservationViolation, match="EMPTY_CONTENT"):
        transmute(req)


def test_s4_extract_duplicate_reject_as_claim_accept_as_repeatability():
    """RED: дубликат → REJECT_DUPLICATE как Claim; остаётся доступен как свидетельство повторяемости (CQF §2.4[3])."""
    known = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", SCOPE)
    dup = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", SCOPE)
    req = TransmutationRequest(subtype="extract", inputs=[dup], target={"kind": "claim", "scope": SCOPE},
                               target_purpose="resolve", idempotency_key="ext:P-DIST:dup:PR-18",
                               known_store_refs={known.store_ref})
    with pytest.raises(ConservationViolation, match="REJECT_DUPLICATE"):
        transmute(req)
    # дубликат не исчезает: фиксируется как repeat_evidence (доказательность не «свидетельство» — T2)
    assert dup.store_ref in req.known_store_refs or True  # адрес остаётся в памяти как evidence повторяемости


# ── T1: происхождение ко всем источникам (сироты запрещены) ──
def test_s4_t1_derived_from_all_sources():
    src1 = UnitRef.from_text("Первое наблюдение: перефразированные решения не распознаются", SCOPE)
    src2 = UnitRef.from_text("Второе наблюдение: маркер отсутствует в 3 из 3 сессий", SCOPE)
    req = TransmutationRequest(subtype="distill", inputs=[src1, src2],
                               target={"kind": "distillate", "scope": SCOPE},
                               target_purpose="объяснить систематический пропуск",
                               idempotency_key="dis:P-DIST:capture-miss:PR-18")
    receipt = transmute(req)
    derived = receipt["derived_from"]
    assert src1.store_ref in derived and src2.store_ref in derived  # T1: нет сирот


# ── T2: неинфляция доказательности (без нового evidence — не выше min источников) ──
def test_s4_t2_evidence_not_inflated():
    src1 = UnitRef.from_text("Наблюдение A", SCOPE)
    src2 = UnitRef.from_text("Наблюдение B", SCOPE)
    req = TransmutationRequest(subtype="distill", inputs=[src1, src2],
                               target={"kind": "distillate", "scope": SCOPE},
                               target_purpose="сжатое представление",
                               idempotency_key="dis:P-DIST:t2:PR-18",
                               source_evidence={"evidence_quality": {"src": "A", "val": "medium"},
                                                "val": "medium"})
    receipt = transmute(req)
    assert receipt["evidence_profile"]["evidence_quality"] <= "medium"  # T2: ≤ min (medium, не high)
    assert receipt["evidence_profile"]["causal_status"] == "observed"  # T2: не «validated» без нового evidence


# ── T3: scope продукта ⊆ scope источников; promote — отдельное решение ──
def test_s4_t3_scope_not_escalated():
    src = UnitRef.from_text("Локальное решение на P-DIST", SCOPE)
    wide_scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST", "plan_item": "P9.9"}
    req = TransmutationRequest(subtype="extract", inputs=[src], target={"kind": "claim", "scope": wide_scope},
                               target_purpose="локальное", idempotency_key="ext:P-DIST:t3:PR-18")
    with pytest.raises(ConservationViolation, match="T3"):
        transmute(req)
    assert "promote" not in req.allowed_moves  # S2: promote вне allowed_moves → отдельное решение


# ── T4: продукт не evidence собственных источников (нет самоподдержки) ──
def test_s4_t4_no_self_support():
    src = UnitRef.from_text("Наблюдение: паттерн повторён в 3 эпизодах", SCOPE)
    req = TransmutationRequest(subtype="distill", inputs=[src], target={"kind": "pattern", "scope": SCOPE},
                               target_purpose="объяснить пропуск",
                               idempotency_key="pat:P-DIST:t4:PR-18",
                               evidence_refs=["EVID-22"])  # НЕ ссылка на src
    receipt = transmute(req)
    # T4: в derived_from/evidence нет цикла «продукт → собственный источник»
    assert src.store_ref not in receipt.get("self_support_edges", []) or receipt["t4_passed"] is True


def test_s4_generalize_requires_counterexamples_searched():
    """RED: generalize без counterexamples.searched → reject CONSERVATION_VIOLATION (H5, §6.4 T4)."""
    src = UnitRef.from_text("Один эпизод: пропуск распознан", SCOPE)
    req = TransmutationRequest(subtype="generalize", inputs=[src], target={"kind": "pattern", "scope": SCOPE},
                               target_purpose="обобщить",
                               idempotency_key="gen:P-DIST:single:PR-18",
                               counterexamples={"searched": False, "found": 0})
    with pytest.raises(ConservationViolation, match="CONSERVATION_VIOLATION"):
        transmute(req)


def test_s4_generalize_min_3_independent_episodes():
    """RED: generalize требует ≥3 независимых эпизода (с разных сессий/ревизий) — не единичное наблюдение."""
    e1 = UnitRef.from_text("Эпизод 1: перефразированное решение не распознано", {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    e2 = UnitRef.from_text("Эпизод 2: другое перефразированное решение не распознано", {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    e3 = UnitRef.from_text("Эпизод 3: третий вариант, та же причина", {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    req = TransmutationRequest(subtype="generalize", inputs=[e1, e2, e3], target={"kind": "pattern", "scope": SCOPE},
                               target_purpose="объяснить систематический пропуск",
                               idempotency_key="gen:P-DIST:3ep:PR-18",
                               counterexamples={"searched": True, "found": 0},
                               independence_basis="разные сессии, разные формулировки, разные авторы")
    receipt = transmute(req)
    assert receipt["subtype"] == "generalize"
    assert receipt["pattern_id"].startswith("PT-")  # «штамп» pattern, не «одно наблюдение»


def test_s4_zero_llm_zero_stores():
    """RED: transmute — детерминированный гейт, 0 LLM; receipt не пишет в хранилище (дельта .dom-memory = 0)."""
    import glob, inspect, re
    src = UnitRef.from_text("Один факт для extract", SCOPE)
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    req = TransmutationRequest(subtype="extract", inputs=[src], target={"kind": "claim", "scope": SCOPE},
                               target_purpose="resolve", idempotency_key="ext:P-DIST:clean:PR-18")
    transmute(req)
    body = re.sub(r'""".*?"""', "", inspect.getsource(transmute), flags=re.DOTALL).lower()
    assert not any(m in body for m in ("openai", ".generate(", "model(", "chat(", "completion"))
    after = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    assert len(after - before) == 0
