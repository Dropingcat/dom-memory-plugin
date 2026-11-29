"""Tests for L0 Trigger Detector (scripts/eanchor_trigger.py)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from eanchor_trigger import ConceptCandidate, detect_spec_variant, check_duplicate  # noqa: E402


class TestDetectSpecVariant(unittest.TestCase):
    def test_detects_spec_variant(self):
        """purpose="spec_variant" → ConceptCandidate with name="OTel"."""
        claim_props = {"purpose": "spec_variant", "name": "OTel", "source_ref": "claim:c1"}
        result = detect_spec_variant("OTel integration needs a spec variant", claim_props)
        self.assertIsNotNone(result)
        self.assertIsInstance(result, ConceptCandidate)
        self.assertEqual(result.name, "OTel")
        self.assertEqual(result.purpose, "spec_variant")

    def test_rejects_non_spec_variant(self):
        """purpose="architecture" → None."""
        result = detect_spec_variant("some text", {"purpose": "architecture"})
        self.assertIsNone(result)

    def test_rejects_empty_text(self):
        """claim_text="" → None."""
        result = detect_spec_variant("", {"purpose": "spec_variant", "name": "X"})
        self.assertIsNone(result)

    def test_rejects_none_text(self):
        """claim_text=None → None."""
        result = detect_spec_variant(None, {"purpose": "spec_variant", "name": "X"})
        self.assertIsNone(result)


class TestCheckDuplicate(unittest.TestCase):
    def test_duplicate_found(self):
        """"OTel" in ["otel", "PXI"] → True."""
        candidate = ConceptCandidate(
            concept_id="c1", name="OTel", source_ref=None,
            purpose="spec_variant", claim_text="test", project_context={},
        )
        self.assertTrue(check_duplicate(candidate, ["otel", "PXI"]))

    def test_duplicate_not_found(self):
        """"OTel" in ["PXI"] → False."""
        candidate = ConceptCandidate(
            concept_id="c1", name="OTel", source_ref=None,
            purpose="spec_variant", claim_text="test", project_context={},
        )
        self.assertFalse(check_duplicate(candidate, ["PXI"]))

    def test_empty_existing(self):
        """Empty existing list → False."""
        candidate = ConceptCandidate(
            concept_id="c1", name="OTel", source_ref=None,
            purpose="spec_variant", claim_text="test", project_context={},
        )
        self.assertFalse(check_duplicate(candidate, []))


if __name__ == "__main__":
    unittest.main()