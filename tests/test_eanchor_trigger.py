#!/usr/bin/env python3
"""tests/test_eanchor_trigger.py — L0: detect_spec_variant, check_duplicate."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from eanchor_trigger import detect_spec_variant, check_duplicate, ConceptCandidate


class TestDetectSpecVariant:
    def test_valid_spec_variant(self):
        c = detect_spec_variant("Use PXI for observability", {
            "purpose": "spec_variant", "name": "PXI", "concept_id": "c1"})
        assert c is not None
        assert c.name == "PXI"
        assert c.claim_text == "Use PXI for observability"
        assert c.purpose == "spec_variant"

    def test_rejects_non_spec_variant(self):
        c = detect_spec_variant("Some text", {"purpose": "decision"})
        assert c is None

    def test_rejects_empty_text(self):
        c = detect_spec_variant("", {"purpose": "spec_variant"})
        assert c is None

    def test_rejects_none_text(self):
        c = detect_spec_variant(None, {"purpose": "spec_variant"})
        assert c is None

    def test_rejects_active_claim(self):
        c = detect_spec_variant("Use PXI", {"purpose": "spec_variant", "is_active": True})
        assert c is None

    def test_rejects_duplicate_flag(self):
        c = detect_spec_variant("Use PXI", {"purpose": "spec_variant", "is_duplicate": True})
        assert c is None

    def test_empty_props(self):
        c = detect_spec_variant("Some text", {})
        assert c is None

    def test_generates_concept_id_if_missing(self):
        c = detect_spec_variant("Use PXI", {"purpose": "spec_variant"})
        assert c is not None
        assert len(c.concept_id) == 8

    def test_carries_project_context(self):
        c = detect_spec_variant("Use PXI", {
            "purpose": "spec_variant", "project_context": {"stack": ["dom"]}})
        assert c is not None
        assert c.project_context["stack"] == ["dom"]

    def test_exception_returns_none(self):
        c = detect_spec_variant(None, None)
        assert c is None


class TestCheckDuplicate:
    def test_detects_duplicate(self):
        cand = ConceptCandidate("c1", "PXI", None, "spec_variant", "text")
        assert check_duplicate(cand, ["PXI", "OTel"])

    def test_case_insensitive(self):
        cand = ConceptCandidate("c1", "pxi", None, "spec_variant", "text")
        assert check_duplicate(cand, ["PXI"])

    def test_no_duplicate(self):
        cand = ConceptCandidate("c1", "PXI", None, "spec_variant", "text")
        assert not check_duplicate(cand, ["OTel", "DORC"])

    def test_empty_list(self):
        cand = ConceptCandidate("c1", "PXI", None, "spec_variant", "text")
        assert not check_duplicate(cand, [])

    def test_duplicate_with_source_ref(self):
        cand = ConceptCandidate("c1", "PXI", "research", "spec_variant", "text")
        assert check_duplicate(cand, ["PXI"])