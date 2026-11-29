#!/usr/bin/env python3
"""scripts/eanchor_audit.py — L5 Audit Layer.

Checks integrity of the E-Anchor trace and determines if escalation is needed.

Rules:
- confidence < threshold → gap
- heuristics with 0 sources → gap
- heuristics with blind_spots → gap
- integrity_score = confidence * 0.6 + (1 - len(gaps)*0.1) * 0.4
- requires_escalation = (require_tribunal AND confidence < 0.5) OR len(gaps) >= 3

stdlib-only. Fail-open.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from eanchor_orchestrator import AnchorTrace

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

AUDIT_TRIGGERS: dict[str, str] = {
    "REJECT": "requires_escalation",
    "DEFER": "requires_escalation",
    "ADAPT": "review_recommended",
}

CONFIDENCE_THRESHOLD: float = 0.4

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class AuditReport:
    """Result of auditing an E-Anchor trace."""

    trace_id: str
    verdict: str
    confidence: float
    requires_escalation: bool
    integrity_score: float
    gaps: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Audit logic
# ---------------------------------------------------------------------------


def audit(trace: AnchorTrace) -> AuditReport:
    """Check integrity of the E-Anchor trace.

    Args:
        trace: Populated AnchorTrace from the pipeline.

    Returns:
        AuditReport with integrity assessment.
    """
    try:
        verdict = trace.decision.verdict if trace.decision else "PENDING"
        confidence = trace.matrix.confidence if trace.matrix else 0.0
        gaps: list[str] = []

        # Gap: confidence below threshold
        if confidence < CONFIDENCE_THRESHOLD:
            gaps.append("low_confidence")

        # Gap: heuristics with 0 sources_cited or with blind_spots
        if trace.matrix is not None:
            for hid, hdata in trace.matrix.heuristics.items():
                sources = hdata.get("sources_cited", 0)
                if sources == 0:
                    gaps.append(f"{hid}_no_sources")
                spots = hdata.get("blind_spots", [])
                if spots:
                    gaps.append(f"{hid}_blind_spots")

        # Integrity score formula
        integrity_score = confidence * 0.6 + (1.0 - len(gaps) * 0.1) * 0.4
        integrity_score = max(0.0, min(1.0, integrity_score))

        # require_tribunal — True when any heuristic has blind_spots
        has_blind_spots = False
        if trace.matrix is not None:
            for hdata in trace.matrix.heuristics.values():
                if hdata.get("blind_spots"):
                    has_blind_spots = True
                    break

        require_tribunal = has_blind_spots
        requires_escalation = (require_tribunal and confidence < 0.5) or len(gaps) >= 3

        return AuditReport(
            trace_id=trace.trace_id,
            verdict=verdict,
            confidence=confidence,
            requires_escalation=requires_escalation,
            integrity_score=integrity_score,
            gaps=gaps,
        )
    except Exception as exc:
        # Fail-open: return minimal report
        print(f"[eanchor_audit] ERROR: {exc}", file=sys.stderr)
        return AuditReport(
            trace_id=trace.trace_id if hasattr(trace, "trace_id") else "",
            verdict="UNKNOWN",
            confidence=0.0,
            requires_escalation=True,
            integrity_score=0.0,
            gaps=[f"audit_error: {exc}"],
        )