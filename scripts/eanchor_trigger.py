#!/usr/bin/env python3
"""scripts/eanchor_trigger.py — L0 Trigger Detector.

Detects spec_variant claim triggers and checks for duplicate concepts.
stdlib-only. Fail-open: errors are logged to stderr, never crash.
"""
from __future__ import annotations

import sys
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ConceptCandidate:
    """A candidate concept extracted from a spec_variant claim."""

    concept_id: str
    name: str
    source_ref: str | None
    purpose: str
    claim_text: str
    project_context: dict[str, Any] = field(default_factory=dict)


def detect_spec_variant(claim_text: str | None, claim_props: dict) -> ConceptCandidate | None:
    """Detect a spec_variant claim.

    Returns None if:
    - purpose != "spec_variant"
    - claim_text is empty/None
    - the concept is active/duplicate

    Args:
        claim_text: The raw text of the claim.
        claim_props: Dictionary with claim properties (purpose, name, source_ref, etc.).

    Returns:
        ConceptCandidate if valid spec_variant, else None.
    """
    try:
        purpose = claim_props.get("purpose", "")

        # Reject non-spec-variant purposes
        if purpose != "spec_variant":
            return None

        # Reject empty/None claim_text
        if not claim_text:
            return None

        # Check for active/duplicate markers in props
        if claim_props.get("is_active") or claim_props.get("is_duplicate"):
            return None

        concept_id = claim_props.get("concept_id", str(uuid.uuid4())[:8])
        name = claim_props.get("name", "unknown")
        source_ref = claim_props.get("source_ref")
        project_context = claim_props.get("project_context", {})

        return ConceptCandidate(
            concept_id=concept_id,
            name=name,
            source_ref=source_ref,
            purpose=purpose,
            claim_text=claim_text,
            project_context=project_context,
        )
    except Exception as exc:
        print(f"[eanchor_trigger] ERROR in detect_spec_variant: {exc}", file=sys.stderr)
        return None


def check_duplicate(candidate: ConceptCandidate, existing_concepts: list[str]) -> bool:
    """True if candidate.name (case-insensitive) is in existing_concepts.

    Args:
        candidate: The concept candidate to check.
        existing_concepts: List of existing concept names (case-insensitive).

    Returns:
        True if a duplicate is found, False otherwise.
    """
    try:
        return candidate.name.lower() in {n.lower() for n in existing_concepts}
    except Exception as exc:
        print(f"[eanchor_trigger] ERROR in check_duplicate: {exc}", file=sys.stderr)
        return False