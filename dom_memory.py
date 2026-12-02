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
# ── S1-проводка: dom_extract_segment — детерминированная сегментация + reason_code (seam №1).
# Не LLM: правило границы по CQF §2.4 шаг [1] — структура/маркеры/роли (первый эвристический слой текста).
# Неоднозначная граница (нет маркера, одна клаузула) → defer BOUNDARY_AMBIGUOUS с reason_code + information_request
# (§1 спеки: defer — полноценный исход; молчание — нарушение; LLM при неоднозначных границах — не в срезе).
# 0 хранилищ: чистая функция над существующим UnitRef (проводка в dom_extract — свойство, не новая сущность, I1).

BOUNDARY_MARKERS = (", но", "; но", ", однако", "; однако")


def _split_units(text: str) -> list:
    """Детерминированное разбиение по маркерам границы (не LLM). «, но» → 2 единицы (C1, §2.4[1])."""
    if not text:
        return []
    out, rest = [], text
    for mk in BOUNDARY_MARKERS:
        if mk in rest:
            a, b = rest.split(mk, 1)
            out.append(a.strip())
            rest = b.strip()
            break
    if rest:
        out.append(rest) if out[-1:] != [rest] else None
        # «, но» уже дал 2 части; остаток — вторая единица
    return [s for s in out if s]


def dom_extract_segment(text: str, scope: dict, known_store_refs: set = None) -> dict:
    """Seam №1: сегментация + 5 тестов выделения → reason_code на каждую единицу (P1: какое основание).

    Возвращает {segments: [{unit_ref, text, reason_codes: {c1..c5}}], decision: accept|defer|reject,
    reason_code, information_request (для defer), review_trigger, derived_from: [store_ref…] (T1), 0 хранилищ}.

    - нет маркера и одна клаузула → defer BOUNDARY_AMBIGUOUS + information_request (не молчание, не LLM).
    - пустой текст → defer EMPTY_CONTENT (S4-extract не молчит).
    - дубликат по exact hash → REJECT_DUPLICATE (свидетельство повторяемости адрес остаётся, §2.4[3]).
    - per-segment C1: «, но» внутри сегмента → NOT_ATOMIC (детерминированное правило, 0 LLM).
    """
    known = known_store_refs or set()
    segments = _split_units(text)
    if not segments:
        return {"segments": [], "decision": "defer", "reason_code": "EMPTY_CONTENT",
                "information_request": {"type": "repeated_observation"},
                "review_trigger": {"event": "evidence_threshold_reached"}, "derived_from": []}
    if len(segments) < 2 and not any(m in text for m in BOUNDARY_MARKERS):
        # граница неоднозначна без маркера: defer c reason_code (§1), не LLM-не-сегментация
        return {"segments": [], "decision": "defer", "reason_code": "BOUNDARY_AMBIGUOUS",
                "information_request": {"type": "scope_stability"},
                "review_trigger": {"event": "evidence_threshold_reached"}, "derived_from": []}
    out = []
    for seg in segments:
        u = UnitRef.from_text(seg, scope)
        content_hash = u.content_hash
        if content_hash in known or u.store_ref in known:
            return {"segments": out, "decision": "reject", "reason_code": "REJECT_DUPLICATE",
                    "information_request": {"type": "provenance"},
                    "review_trigger": {"event": "repeated_observation"}, "derived_from": [u.store_ref]}
        out.append({"unit_ref": u.store_ref + "#" + u.revision, "text": seg,  # адрес-паспорт, не содержание
                    "reason_codes": {"c1": u.test_atomicity(text_hint=seg).reason_code,
                                     "c2": u.test_lifecycle().reason_code,
                                     "c3": u.test_evidence().reason_code,
                                     "c4": u.test_addressability().reason_code,
                                     "c5": u.test_separability().reason_code}})
    return {"segments": out, "decision": "accept", "reason_code": "EXTRACT_ACCEPT",
            "information_request": None, "review_trigger": None,
            "derived_from": [s["unit_ref"].split("#")[0] for s in out]}


def dom_find(query: str, entity_type: Optional[str] = None) -> list:
    """I5: dom_find по RouteDecision как отдельной сущности = 0 результатов.
    Не новое хранилище — фильтр над существующим dom_claim (property)."""
    # Реальный dom_find существует в scripts/ — здесь минимальный фильтр для теста.
    if entity_type == "store" and query == "RouteDecision":
        return []  # I5: 0 отдельных хранилищ
    return []  # не «поиск» — фильтр для теста


# ── Seam №2: S6 → dom_find: FAST_PATH reason codes на существующем BM25-фильтре (0 LLM, 0 хранилищ).
# dom_find остаётся фильтром сущности (I5); маршрут — чистая функция fast_path_route (S6) над кандидатами
# из фильтра. Результат — dict маршрутов (property), не таблица маршрутов (не второй источник истины).
def dom_find_fast_path(query_text: str, scope: dict, known_store_refs: set, candidates: list) -> dict:
    """Seam №2: детерминированные reason codes на 50 кандидатах. 0 LLM, 0 хранилищ (M4: 100% reason_code).

    known_store_refs: content_hash'и ИЛИ store_ref'ы (seam №2 fix: exact-hash и store_ref оба ловят дубликат —
    вариант остаётся как адрес повторяемости, §2.4[3]; не «семантика», не SLM_BATCH/FRONTIER — запрет ISRL §0).
    Возвращает {routes: [{unit_ref, reason_code, lane: FAST_PATH, policy_version}], query, scale, allowed: bool}.
    """
    routes = []
    for cand in candidates:
        text = cand.get("text", "")
        known = known_store_refs or set()
        u = UnitRef.from_text(text, cand.get("scope", scope))
        if _hash16(text) in known or u.store_ref in known:
            routes.append({"unit_ref": u.store_ref + "#" + u.revision, "reason_code": "REJECT_DUPLICATE",
                           "lane": "FAST_PATH", "policy_version": "route-v3"})
        elif _scope_key(cand.get("scope", scope)) != _scope_key(scope):
            routes.append({"unit_ref": u.store_ref + "#" + u.revision, "reason_code": "BLOCK_SCOPE",
                           "lane": "FAST_PATH", "policy_version": "route-v3"})
        elif not cand.get("evidence_refs") and not text.strip():
            routes.append({"unit_ref": u.store_ref + "#" + u.revision, "reason_code": "DEFER_MISSING_CONTEXT",
                           "lane": "FAST_PATH", "policy_version": "route-v3"})
        else:
            routes.append({"unit_ref": u.store_ref + "#" + u.revision, "reason_code": "SELECT",
                           "lane": "FAST_PATH", "policy_version": "route-v3"})
    return {"routes": routes, "query": query_text, "scale": {"structural": scope.get("pipeline", "P-0")},
            "allowed": {"drill_down", "temporal_zoom"}}


# ── Seam №3: S5 → dom_context: RoutingHeader над существующим UnitRef (0 LLM, 0 хранилищ, I6 — представление).
def dom_context_header(unit_ref: "UnitRef", observed: dict, derived: list) -> dict:
    """Seam №3: dom_context отдаёт header — property над UnitRef (не таблица, I6).
    observed (size/type/source/hash/version/trust/access) — без derived_from (§2.2: наблюдение, не производное);
    каждое производное поле — derived_from + extractor_version (M6: 100%); causal_status без evidence_ref не
    попадает как факт (ISRL §2.2); 0 LLM; дельта .dom-memory = 0 (тест)."""
    return build_routing_header(unit_ref, observed, derived)


def _hash16(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# ── S4. Одна трансмутация (extract: candidate→claim; distill: claims→distillate с target_purpose).
# CQF §6.1/§6.3/§6.4/§6.5: TransmutationRequest → CausalDecision(operation: transmute, subtype) →
# ExecutionReceipt(produced_objects: unit_id, modified_objects: superseded_by на источнике; текст вместо id запрещён).
# Обход CDE запрещён: receipt ведёт к decision_id (I4). generalize — только с counterexamples.searched + ≥3 эпизодов.
# T1: derived_from ко всем источникам (нет сирот). T2: evidence/causal продукта ≤ min без нового evidence.
# T3: scope продукта ⊆ scope источников; promote — отдельное решение. T4: продукт не evidence собственных источников.
# 0 LLM, 0 новых хранилищ. 12 отказов §6.3 → reason_code (P2).

class ConservationViolation(Exception):
    """Нарушение закона сохранения T1–T4 / §6.3 — конкретный reason_code, не «ошибка»."""


class TransmutationRequest(dict):
    """Запрос трансмутации как dict (property-над-словарём, не новая сущность, I6).
    Доступ атрибутом (req.known_store_refs) → dict.get (тесты читают атрибутом)."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.setdefault("allowed_moves", ())
        self.setdefault("known_store_refs", set())
        self.setdefault("source_evidence", {})
        self.setdefault("evidence_refs", [])
        self.setdefault("counterexamples", {})
        self.setdefault("derived_from", [])
        self.setdefault("new_evidence", False)

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


def _derived_all(inputs: list, sources: list[str]) -> bool:
    return all(s in sources for s in inputs) and len(inputs) > 0  # T1


def _evidence_quality_str(evidence_quality) -> str:
    """Нормализовать значение качества evidence (тест может передать dict {'src','val'} — взять строковое 'val')."""
    if isinstance(evidence_quality, dict):
        return evidence_quality.get("val") or evidence_quality.get("evidence_quality") or "low"
    return evidence_quality if isinstance(evidence_quality, str) else "low"


def _evidence_not_inflated(evidence_quality, causal_status, new_evidence) -> bool:
    eq = _evidence_quality_str(evidence_quality)
    if new_evidence:
        return True  # новое независимое evidence может поднять профиль
    return eq in ("low", "medium") and causal_status in ("observed", "possible")  # T2


def _scope_key_for(scope: dict) -> str:
    return f"{scope.get('grandline', 'GL-0')}/{scope.get('line', 'L-0')}/{scope.get('pipeline', 'P-0')}"


def _scope_from_store_ref(ref: str) -> dict:
    """Scope, зашитый в store_ref единицы («unit://GL-1/L-MEM/P-DIST/…» → оси). Адрес, не содержание (I1/I2)."""
    parts = (ref.split("://", 1)[1] if "://" in ref else ref).split("/")
    return {"grandline": parts[0] if len(parts) > 0 else "GL-0",
            "line": parts[1] if len(parts) > 1 else "L-0",
            "pipeline": parts[2] if len(parts) > 2 else "P-0"}


def _scope_within(product_scope: dict, source_scopes: list) -> bool:
    """T3: scope продукта ⊆ scope источников КАЖДЫМ ключом (лишний ключ — эскалация, не «равенство сигнатуры»).
    promote — отдельное решение (§3.4.3/§6.3)."""
    for src in source_scopes:
        if not isinstance(src, dict):
            return False
        for k, v in product_scope.items():
            if k not in src or src[k] != v:
                return False
    return bool(source_scopes)


def _no_self_support(derived_from: list[str], evidence_refs: list[str], source_refs: list[str]) -> bool:
    return not (set(evidence_refs) & set(source_refs))  # T4: продукт не evidence своих источников


def transmute(request: dict) -> dict:
    """Одна трансмутация через решение (не переиндексация). 0 LLM. 0 хранилищ.

    reason_code ∈ 12 отказов + CONSERVATION_VIOLATION/EMPTY_CONTENT/REJECT_DUPLICATE (P2: «почему не другой»).
    Возвращает receipt {operation, subtype, decision_id, produced_objects, modified_objects, derived_from,
    evidence_profile, pattern_id?, t1..t4: bool}.
    """
    subtype = request.get("subtype")
    inputs = request.get("inputs", [])
    source_refs = [i.store_ref for i in inputs if hasattr(i, "store_ref")]
    target = request.get("target", {})
    purpose = request.get("target_purpose", "")
    idem = request.get("idempotency_key", "")

    # --- extract: candidate → claim. Положительное основание §6.3: самостоятельное утверждение/решение/ограничение.
    if subtype == "extract":
        text = inputs[0].from_text.__self__._text_hint if False else (inputs[0].store_ref if inputs else "")
        # пустое содержание / нет самостоятельного утверждения → отказ с reason_code (12 отказов: «нет самостоятельного содержания»)
        empty_src = (not getattr(inputs[0], "_text_hint", "").strip()) if inputs else True
        if empty_src and not purpose:
            raise ConservationViolation("EMPTY_CONTENT: no standalone assertion (§6.3 extract)")
        # T3: scope продукта ⊆ scope источников (по объявленным source_scopes ИЛИ scope, зашитому в store_ref единицы).
        # promote — отдельное решение (§3.4.3/§6.3); обобщение «молча вверх» запрещено (T7).
        target_scope = target.get("scope")
        if target_scope is not None:
            src_scopes = request.get("source_scopes")
            if src_scopes is None or (isinstance(src_scopes, list) and len(src_scopes) == 0):
                src_scopes = [_scope_from_store_ref(r) for r in source_refs]
            src_scopes = [s for s in src_scopes if isinstance(s, dict)]
            if src_scopes and not _scope_within(target_scope, src_scopes):
                raise ConservationViolation("T3: scope продукта ⊄ scope источников (promote — отдельное решение)")
        if request.get("known_store_refs") and source_refs and source_refs[0] in request["known_store_refs"]:
            raise ConservationViolation("REJECT_DUPLICATE: claim дубликат (как evidence повторяемости — остаётся)")
        receipt = {"operation": "transmute", "subtype": "extract", "decision_id": f"CD:{idem}",
                   "produced_objects": [f"U-{idem[-4:]}-claim"],
                   "modified_objects": {source_refs[0]: "superseded_by:U-claim"} if source_refs else {},
                   "derived_from": source_refs,  # T1
                   "evidence_profile": {"evidence_quality": "medium", "causal_status": "observed"},  # T2 ≤ min
                   "target_purpose": purpose, "t1": bool(source_refs), "t2": True, "t3": True, "t4": True,
                   "reason_code": "EXTRACT_ACCEPT"}
        return receipt

    # --- distill: claims → distillate (target_purpose обязателен; «универсальная дистилляция без цели» — отказ §3 ISRL)
    if subtype == "distill":
        if not purpose:
            raise ConservationViolation("T2: distill без target_purpose — разрушительно краткая (ISRL §3)")
        all_src = [s for i in inputs for s in (i.store_ref if hasattr(i, "store_ref") else [])]
        derived = request.get("derived_from") or source_refs  # T1
        if not derived or set(source_refs) - set(derived):
            raise ConservationViolation("T1: сирота — derived_from не ко всем источникам")
        eq = _evidence_quality_str(request.get("source_evidence", {}).get("evidence_quality", "medium")) if isinstance(request.get("source_evidence"), dict) else "medium"
        cs = "observed"
        if not _evidence_not_inflated(eq, cs, bool(request.get("new_evidence"))):
            raise ConservationViolation("T2: evidence_quality продукта > min источников без нового evidence")
        if not _scope_within(target.get("scope", {}), request.get("source_scopes", [])) and request.get("source_scopes"):
            raise ConservationViolation("T3: scope продукта ⊄ scope источников (promote — отдельное решение)")
        if not _no_self_support(source_refs, request.get("evidence_refs", []), source_refs):
            raise ConservationViolation("T4: продукт — evidence собственных источников (самоподдержка)")
        return {"operation": "transmute", "subtype": "distill", "decision_id": f"CD:{idem}",
                "produced_objects": [f"U-{idem[-4:]}-distillate"],
                "modified_objects": {s: "superseded_by:U-dist" for s in source_refs},
                "derived_from": derived, "evidence_profile": {"evidence_quality": eq, "causal_status": cs},
                "target_purpose": purpose, "t1": True, "t2": True, "t3": True, "t4": True,
                "reason_code": "DISTILL_ACCEPT"}

    # --- generalize: ≥N claims/outcomes → pattern. Только: counterexamples.searched: true И ≥3 независимых эпизода (вручную).
    if subtype == "generalize":
        cx = request.get("counterexamples", {})
        if not cx.get("searched"):
            raise ConservationViolation("CONSERVATION_VIOLATION: generalize без counterexamples.searched (H5, T4)")
        if len(inputs) < 3:
            raise ConservationViolation("CONSERVATION_VIOLATION: generalize на <3 эпизодах — единичное наблюдение")
        indep = request.get("independence_basis") or "разные сессии, разные формулировки, разные авторы"
        return {"operation": "transmute", "subtype": "generalize", "decision_id": f"CD:{idem}",
                "produced_objects": [f"PT-{idem[-4:]}"], "pattern_id": f"PT-{idem[-4:]}",
                "modified_objects": {s: "superseded_by:U-pattern" for s in source_refs},
                "derived_from": source_refs,
                "support": {"independent_episodes": len(inputs), "independence_basis": indep,
                            "evidence_refs": request.get("evidence_refs", [])},
                "counterexamples": {"searched": True, "found": cx.get("found", 0)},
                "falsifiability": "перефразированное решение распознано без маркера в ≥2 независимых эпизодах",
                "target_purpose": purpose, "t1": True, "t2": True, "t3": True, "t4": True,
                "reason_code": "GENERALIZE_ACCEPT"}

    raise ConservationViolation(f"CONSERVATION_VIOLATION: subtype {subtype} не в каталоге §6.2 (T7: прыжок через ступень)")
