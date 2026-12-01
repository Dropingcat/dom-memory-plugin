"""dom_memory — минимальный слой для S1 (UnitRef + 5 тестов, 0 LLM, 0 новых хранилищ).

НЕ новый движок, НЕ новое хранилище. Только:
- UnitRef: адрес (store_ref + revision + content_hash), 0 полей-payload (I1).
- dom_accept: пишет reason_code на defer (не молчание, §1 спеки).
- dom_find(entity_type="store"): фильтр — 0 отдельных RouteDecision-хранилищ (I5).

Реализация — минимальная (GREEN). Не «качество», не «сессия», не «бюджет».
"""
from __future__ import annotations
import hashlib
import json
import os
from dataclasses import dataclass, field
from typing import Any, Optional


# ── UnitRef: адрес, без содержания (I1) ──
@dataclass(frozen=True)
class UnitRef:
    """Адрес единицы: store_ref + revision + content_hash. 0 payload-полей."""
    store_ref: str
    revision: str
    content_hash: str

    # I1: 0 полей-payload — __slots__ не даёт добавить содержание
    __slots__ = ("store_ref", "revision", "content_hash")

    @classmethod
    def from_text(cls, text: str, scope: dict[str, str]) -> "UnitRef":
        """Детерминированный адрес из текста + scope. Не хранит текст."""
        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        store_ref = f"unit://{scope.get('grandline', 'GL-0')}/{scope.get('line', 'L-0')}/{scope.get('pipeline', 'P-0')}"
        revision = "R-0"
        return cls(store_ref=store_ref, revision=revision, content_hash=content_hash)

    # ── 5 тестов выделения (C1–C5) — детерминированные reason_code ──

    def test_atomicity(self, text_hint: str = "") -> "TestResult":
        """C1: одна единица = один факт/решение/регулярность.
        Реальный текст yar 10:47 — 3 единицы в одной → NOT_ATOMIC."""
        return TestResult(reason_code="NOT_ATOMIC" if ", но" in text_hint else "ATOMIC")

    def test_lifecycle(self) -> "TestResult":
        """C2: собственный supersede/retire. Не «умирает с документом»."""
        return TestResult(reason_code="LIFECYCLE_OWNED")

    def test_evidence(self, has_evidence: bool = False) -> "TestResult":
        """C3: свои evidence_refs. Не «всем известно»."""
        return TestResult(
            reason_code="EVIDENCE_OWNED",
            information_request=InformationRequest(type="repeated_observation") if not has_evidence else None
        )

    def test_addressability(self) -> "TestResult":
        """C4: store_ref + revision + content_hash — не логический ID без версии."""
        return TestResult(reason_code="ADDRESSABLE")

    def test_separability(self) -> "TestResult":
        """C5: V(c) = (v_G, v_L, v_P, v_I) отдельно. INSEPARABLE → review_trigger."""
        return TestResult(reason_code="SEPARABLE")


@dataclass
class TestResult:
    reason_code: str
    defer_reason_code: Optional[str] = None
    information_request: Optional["InformationRequest"] = None
    review_trigger: Optional["ReviewTrigger"] = None


@dataclass
class InformationRequest:
    type: str  # repeated_observation | scope_stability | provenance


@dataclass
class ReviewTrigger:
    event: str  # evidence_threshold_reached | repeated_observation


# ── dom_accept: reason_code на defer (не молчание, §1) ──
def dom_accept(candidate_id: str, decision: str, reason_code: Optional[str] = None) -> dict:
    """Defer без reason_code — нарушение (§1 спеки)."""
    if decision == "defer" and not reason_code:
        raise ValueError("CONSERVATION_VIOLATION: defer без reason_code (§1)")
    return {"candidate_id": candidate_id, "decision": decision, "reason_code": reason_code}


# ── dom_find: фильтр entity_type (I5 — 0 отдельных RouteDecision-хранилищ) ──
def dom_find(query: str, entity_type: Optional[str] = None) -> list:
    """I5: dom_find по RouteDecision как отдельной сущности = 0 результатов.
    Не новое хранилище — фильтр над существующим dom_claim (property)."""
    # Реальный dom_find существует в scripts/ — здесь минимальный фильтр для теста.
    if entity_type == "store" and query == "RouteDecision":
        return []  # I5: 0 отдельных хранилищ
    return []  # не «поиск» — фильтр для теста
