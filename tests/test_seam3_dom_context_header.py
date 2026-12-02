"""Seam №3: S5 → dom_context — RoutingHeader как property над UnitRef (0 LLM, 0 хранилищ, I6).

RED → GREEN → REFACTOR: dom_context_header(unit_ref, observed, derived) — над существующим build_routing_header (S5).
Отдельной таблицы header нет (I6: дельта .dom-memory = 0); observed без derived_from (§2.2 — наблюдение,
не производное); каждое производное поле с derived_from+extractor_version (M6 100%); causal_status без
evidence_ref не попадает как факт (ISRL §2.2).
"""
import glob
import inspect
import os
import re

import pytest
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_seam3_header_observed_without_derived_from():
    """RED→GREEN: observed-поля (size/type/source/hash/version/trust/access) в header БЕЗ derived_from."""
    from dom_memory import UnitRef, dom_context_header
    u = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой",
                          {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    obs = {"unit_size": 142, "media_type": "text/markdown", "source_type": "tool_observation",
           "content_hash": u.content_hash, "header_version": 1, "trust_class": "project_internal",
           "access_scope": "line:memory_evolution"}
    h = dom_context_header(u, obs, [])
    for k in obs:
        assert k in h  # observed как есть
        assert "derived_from" not in h or k not in h.get("derived_from", {})  # не производное (§2.2)


def test_seam3_derived_fields_carry_derived_from_and_extractor_version():
    """RED→GREEN: производные поля — derived_from + extractor_version на каждом (M6=100%)."""
    from dom_memory import UnitRef, dom_context_header
    u = UnitRef.from_text("Дистилляция без target_purpose — разрушительно краткая",
                          {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    derived = [{"field": "ngram_terms", "value": ["paraphrase"], "kind": "derived"},
               {"field": "bm25_terms", "value": ["paraphrase"], "kind": "derived"},
               {"field": "topic_claim", "value": "пропуск перефразированных решений", "kind": "claim",
                "evidence_ref": "EVID-22"}]
    h = dom_context_header(u, {}, derived)
    assert h["derived_from"]["ngram_terms"] == u.store_ref
    assert h["derived_extractor_versions"]["ngram_terms"] == "header-builder-0.2"
    assert h["derived_from"]["topic_claim"] == u.store_ref
    assert "topic_claim_evidence_ref" in h


def test_seam3_causal_status_without_evidence_not_a_fact():
    """RED→GREEN: causal_status без evidence_ref не попадает в header как наблюдение-факт (ISRL §2.2)."""
    from dom_memory import UnitRef, dom_context_header
    u = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой",
                          {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"})
    derived = [{"field": "causal_status", "value": "hypothesis", "kind": "claim"}]  # без evidence_ref
    h = dom_context_header(u, {}, derived)
    assert "causal_status" not in h  # не факт без основания (опаснее полного текста, §2.2)


def test_seam3_zero_llm_zero_stores_deterministic():
    """RED→GREEN: 0 LLM-маркеров в теле (структурный тест — не «не вызвали»), дельта .dom-memory = 0,
    тот же UnitRef+поля → тот же header (детерминизм, не «полнота»)."""
    import hashlib
    from dom_memory import UnitRef, dom_context_header
    src = inspect.getsource(dom_context_header)
    body = re.sub(r'""".*?"""', "", src, flags=re.DOTALL).lower()
    assert not any(m in body for m in ("openai", ".generate(", "model(", "chat(", "completion", "invoke("))
    scope = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}
    u = UnitRef.from_text("Блок Q стоит между потребностью в знании и его доставкой", scope)
    obs = {"unit_size": 1, "media_type": "text/markdown"}
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    h1 = dom_context_header(u, obs, [{"field": "ngram_terms", "value": ["x"], "kind": "derived"}])
    h2 = dom_context_header(u, obs, [{"field": "ngram_terms", "value": ["x"], "kind": "derived"}])
    assert h1 == h2
    after = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    assert len(after - before) == 0  # I6: 0 новых хранилищ (property-представление)
