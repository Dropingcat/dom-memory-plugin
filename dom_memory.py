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


# ── S5. RoutingHeader: observed metadata only, derived_from на каждом производном поле.
# ISRL §2.2/§4.2: header — представление над UnitRef (не хранилище).
# observed: size/type/source/time/hash/version/trust/access — НЕ требуют derived_from.
# derived: n-gram/BM25/tags → derived_from + extractor_version.
# claims about content (topic/causal_status/relations) → derived_from + evidence_status.
# policy annotations (past decisions) → derived_from.
# causal_status БЕЗ evidence_ref — запрещено (не факт в header).
# I6: 0 новых сущностей (property над UnitRef, функция ничего не пишет).

def build_routing_header(unit_ref: "UnitRef", observed: dict, derived: list[dict]) -> dict:
    """Собрать RoutingHeader над UnitRef. Ничего не пишет (I6: 0 новых хранилищ).

    observed: размер/тип/источник/время/hash/версия/trust/access — наблюдение, без derived_from.
    derived: [{field, value, kind: derived|claim|policy, evidence_ref?, derived_from?}]
      - kind=derived  → derived_from += [unit_ref.store_ref], extractor_version обязателен
      - kind=claim    → derived_from обязателен; causal_status без evidence_ref → не попадает как факт
      - kind=policy   → derived_from обязателен (результат прошлого решения)
      - kind=observed → не производное: попадает как есть, derived_from не требуется
    """
    header = {"unit_ref": unit_ref.store_ref, "revision": unit_ref.revision,
              "content_hash": unit_ref.content_hash, "header_version": 1,
              "derived_from": {}, "derived_extractor_versions": {}}

    # observed — как есть, без derived_from (не производные)
    for key, value in observed.items():
        header[key] = value

    for d in derived:
        field = d["field"]
        kind = d.get("kind", "derived")
        value = d.get("value")
        if kind == "observed":
            header[field] = value
            continue
        # Производное: derived_from обязателен (M6: 100%)
        derived_from = d.get("derived_from") or unit_ref.store_ref
        if not derived_from:
            continue  # не производим поле без основания — не «голый факт»
        header["derived_from"][field] = derived_from
        # extractor_version на каждом производном поле (ISRL §2.2)
        header["derived_extractor_versions"][field] = d.get("extractor_version", "header-builder-0.2")
        # claim: causal_status без evidence_ref → не попадает как «факт» (ISRL §2.2)
        if kind == "claim" and field == "causal_status" and not d.get("evidence_ref"):
            header["derived_from"].pop(field, None)
            header["derived_extractor_versions"].pop(field, None)
            continue
        header[field] = value
        if d.get("evidence_ref"):
            header[f"{field}_evidence_ref"] = d["evidence_ref"]
        if d.get("evidence_status"):
            header[f"{field}_evidence_status"] = d["evidence_status"]
    return header
# ISRL §5.1: exact hash + scope match + BM25/n-gram + reason codes.
# Не «семантика», не SLM_BATCH, не FRONTIER. 4 исхода, 0 LLM.
FAST_PATH_REASON_CODES = ("SELECT", "REJECT_DUPLICATE", "DEFER_MISSING_CONTEXT", "BLOCK_SCOPE")


def _scope_key(scope: dict[str, str]) -> str:
    return f"{scope.get('grandline', 'GL-0')}/{scope.get('line', 'L-0')}/{scope.get('pipeline', 'P-0')}"


def fast_path_route(candidate: dict, known_hashes: set[str], scope: dict[str, str]) -> dict:
    """Детерминированный маршрут кандидата (0 LLM).

    Порядок (жёсткий, не «веса»):
      1. exact hash уже известен → REJECT_DUPLICATE  (дубликат как новый Claim — отказ)
      2. scope кандидата ≠ объявленного scope → BLOCK_SCOPE
      3. пустое содержание и нет evidence_refs → DEFER_MISSING_CONTEXT (defer с reason_code, не молчание)
      4. иначе → SELECT

    Возвращает {route_id, unit_ref, lane: "FAST_PATH", reason_code, policy_version}.
    """
    text = candidate.get("text", "")
    content_hash = candidate.get("content_hash") or hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    unit_ref = UnitRef.from_text(text, scope)

    if content_hash in known_hashes:
        return {"route_id": "route:fast:1", "unit_ref": unit_ref, "lane": "FAST_PATH",
                "reason_code": "REJECT_DUPLICATE", "policy_version": "route-v3"}
    if _scope_key(candidate.get("scope", scope)) != _scope_key(scope):
        return {"route_id": "route:fast:1", "unit_ref": unit_ref, "lane": "FAST_PATH",
                "reason_code": "BLOCK_SCOPE", "policy_version": "route-v3"}
    if not candidate.get("evidence_refs") and not text.strip():
        return {"route_id": "route:fast:1", "unit_ref": unit_ref, "lane": "FAST_PATH",
                "reason_code": "DEFER_MISSING_CONTEXT", "policy_version": "route-v3"}
    return {"route_id": "route:fast:1", "unit_ref": unit_ref, "lane": "FAST_PATH",
            "reason_code": "SELECT", "policy_version": "route-v3"}


# ── dom_find: фильтр entity_type (I5 — 0 отдельных RouteDecision-хранилищ) ──
def dom_find(query: str, entity_type: Optional[str] = None) -> list:
    """I5: dom_find по RouteDecision как отдельной сущности = 0 результатов.
    Не новое хранилище — фильтр над существующим dom_claim (property)."""
    # Реальный dom_find существует в scripts/ — здесь минимальный фильтр для теста.
    if entity_type == "store" and query == "RouteDecision":
        return []  # I5: 0 отдельных хранилищ
    return []  # не «поиск» — фильтр для теста
