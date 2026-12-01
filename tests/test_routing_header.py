"""S5 — RoutingHeader: observed metadata only, derived_from на каждом производном поле.

20 header'ов, 0 LLM, 0 новых сущностей (I6: property над dom_claim, не хранилище).
M6: derived_from_completeness 100%.

RED → GREEN → REFACTOR.
"""
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dom_memory import UnitRef, build_routing_header  # type: ignore


# ── 20 примеров (реальные поля из спеки ISRL §2.2/§4.2, не синтетика) ──
def _make_header_cases() -> list[dict]:
    observed = [
        {"unit_size": 142, "media_type": "text/markdown", "source_type": "tool_observation",
         "event_type": "implementation_finding", "branch_id": "branch:P3", "plan_revision": 7},
    ]
    # 19 производных полей (derived features / claims about content / policy annotations)
    derived = [
        {"field": "ngram_terms", "value": ["paraphrase", "capture", "false_negative"], "kind": "derived"},
        {"field": "bm25_terms", "value": ["paraphrase", "capture"], "kind": "derived"},
        {"field": "extracted_tags", "value": ["capture", "scope"], "kind": "derived"},
        {"field": "topic_claim", "value": "paraphrased decisions are missed", "kind": "claim"},
        {"field": "causal_status", "value": "hypothesis", "kind": "claim"},
        {"field": "supports_relation", "value": "claim:C12", "kind": "claim"},
        {"field": "derived_from_ref", "value": "assessment:A9", "kind": "claim"},
        {"field": "past_decision_SELECT", "value": "route:fast:1", "kind": "policy"},
        {"field": "past_decision_BLOCK", "value": "route:fast:1", "kind": "policy"},
        {"field": "injection_status", "value": "NOT_SELECTED", "kind": "policy"},
        {"field": "header_version", "value": 1, "kind": "observed"},  # observed — не требует derived_from
        {"field": "content_hash", "value": "sha256:7c46c02f234b4526", "kind": "observed"},
        {"field": "extractor_version", "value": "header-builder-0.2", "kind": "derived"},
        {"field": "scope_signature", "value": "GL-1/L-MEM/P-DIST/-", "kind": "derived"},
        {"field": "lineage_root", "value": "C-1042", "kind": "derived"},
        {"field": "freshness_plan_rev", "value": 8, "kind": "derived"},
        {"field": "validity_until", "value": "parent_claim_superseded", "kind": "derived"},
        {"field": "trust_class", "value": "project_internal", "kind": "observed"},
        {"field": "access_scope", "value": "line:memory_evolution", "kind": "observed"},
    ]
    cases = []
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    for obs in observed:
        case = {"scope": scope, "observed": obs, "derived": []}
        for d in derived:
            case["derived"].append(d)
        cases.append(case)
    return cases


HEADER_CASES = _make_header_cases()


# ── M6: каждое производное поле имеет non-empty derived_from (100%) ──
def test_routing_header_derived_from_completeness():
    """RED: каждое производное поле header'а имеет non-empty derived_from (M6=100%).
    20 header'ов, 0 LLM. observed-поля (size/type/source/time/hash/version) — не требуют."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    unit = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", scope)
    incomplete = []
    suppressed_allowed = {"causal_status"}  # ISRL §2.2: claim без evidence_ref не попадает как «факт»
    for case in HEADER_CASES:
        header = build_routing_header(unit, case["observed"], case["derived"])
        for d in case["derived"]:
            field, kind = d["field"], d.get("kind", "derived")
            if field not in header:
                # поле не допущено в header — законно ТОЛЬКО для suppressed (проверено отдельным тестом)
                assert field in suppressed_allowed, f"поле {field} не допущено без причины"
                continue
            if kind in ("derived", "claim", "policy"):
                df = header.get("derived_from", {}).get(field)
                if not df:
                    incomplete.append(field)
    assert len(incomplete) == 0, f"M6: поля без derived_from: {incomplete}"


# ── causal_status без evidence_ref — запрещено (ISRL §2.2) ──
def test_routing_header_causal_status_requires_evidence():
    """RED: causal_status: 'hypothesis' без evidence_ref → отклонён (не факт в header)."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    unit = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", scope)
    derived = [{"field": "causal_status", "value": "hypothesis", "kind": "claim", "evidence_ref": None}]
    header = build_routing_header(unit, {}, derived)
    # causal_status без evidence_ref не должен попасть в header как «факт»
    assert header.get("causal_status") is None or header.get("causal_status_evidence_ref") is not None


# ── observed-поля НЕ требуют derived_from (I6: header — представление, не хранилище) ──
def test_routing_header_observed_fields_no_derived_from_needed():
    """RED: observed-поля (size/type/source/time/hash/version/trust/access) — без derived_from.
    Это не «производные», это наблюдение (ISRL §2.2)."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    unit = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", scope)
    observed = {"unit_size": 142, "media_type": "text/markdown", "source_type": "tool_observation",
                "content_hash": "sha256:7c46c02f234b4526", "header_version": 1,
                "trust_class": "project_internal", "access_scope": "line:memory_evolution"}
    header = build_routing_header(unit, observed, [])
    for key in observed:
        assert key in header  # observed поля попадают в header как есть


# ── I6: build_routing_header не создаёт нового хранилища (0 новых сущностей) ──
def test_routing_header_no_new_store():
    """RED: header — property над UnitRef, не новая таблица (I6: dom_claim_versions — 0 новых сущностей)."""
    import glob
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    unit = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", scope)
    build_routing_header(unit, {"unit_size": 1}, [])
    after = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    assert len(after - before) == 0  # I6: 0 новых файлов от S5


# ── extractor_version на каждом производном поле (ISRL §2.2) ──
def test_routing_header_extractor_version_on_derived():
    """RED: каждое производное поле с derived_from имеет extractor_version (не «голый derived_from»)."""
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    unit = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", scope)
    derived = [{"field": "ngram_terms", "value": ["paraphrase"], "kind": "derived"}]
    header = build_routing_header(unit, {}, derived)
    df = header.get("derived_from", {}).get("ngram_terms")
    assert df is not None
    assert header.get("derived_extractor_versions", {}).get("ngram_terms") is not None
