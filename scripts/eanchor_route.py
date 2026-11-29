#!/usr/bin/env python3
"""scripts/eanchor_route.py — L3 Route Decider.

Consumes a WeightMatrix and produces a RouteDecision with:
- Human-readable rationale with claim references
- Actionable next_steps
- Blockers (for REJECT verdicts)
- adapt_strategy (for ADAPT verdicts)

stdlib-only. Fail-open.
"""
from __future__ import annotations

from dataclasses import dataclass, field


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

# Heuristics relevant for ADAPT strategy determination
_ADAPT_HEURISTICS: frozenset[str] = frozenset({"E15", "E16", "E17", "E18"})


@dataclass
class RouteDecision:
    """Result of the L3 route decision process."""

    verdict: str = "PENDING"
    rationale: str = ""
    next_steps: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    adapt_strategy: str | None = None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _deduce_adapt_strategy(heuristics: dict[str, dict]) -> str:
    """Determine ADAPT strategy from E15/E16/E17/E18 heuristic verdicts.

    Returns CONFLICT when at least one says OVERKILL and another says
    NOT_OVERKILL (or the spread of verdicts is broad).  Otherwise FITS
    when all agree, or PARTIAL when mixed but not conflicting.
    """
    relevant: dict[str, str] = {}
    for hid in _ADAPT_HEURISTICS:
        hdata = heuristics.get(hid)
        if hdata is not None:
            relevant[hid] = hdata.get("verdict", "")

    if not relevant:
        return "PARTIAL"

    verdicts = set(relevant.values())

    has_overkill = "OVERKILL" in verdicts
    has_not_overkill = "NOT_OVERKILL" in verdicts

    if has_overkill and has_not_overkill:
        return "CONFLICT"

    if len(verdicts) == 1 and has_overkill:
        return "FITS"

    return "PARTIAL"


def _collect_blockers(heuristics: dict[str, dict]) -> list[str]:
    """Collect all blind_spots from heuristics as blockers."""
    blockers: list[str] = []
    for hid, hdata in heuristics.items():
        spots = hdata.get("blind_spots", [])
        if isinstance(spots, list):
            for spot in spots:
                if spot:
                    blockers.append(f"[{hid}] {spot}")
    return blockers


def _collect_unsourced_heuristics(heuristics: dict[str, dict]) -> list[str]:
    """Collect heuristic IDs where sources_cited is 0 or missing."""
    unsourced: list[str] = []
    for hid, hdata in heuristics.items():
        cited = hdata.get("sources_cited", 0)
        if cited == 0:
            unsourced.append(hid)
    return unsourced


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def decide_route(matrix: "WeightMatrix") -> RouteDecision:  # noqa: F821
    """Build a RouteDecision from a WeightMatrix.

    Args:
        matrix: Populated WeightMatrix (output of L2).

    Returns:
        RouteDecision with verdict-matched rationale, next steps, blockers,
        and adapt strategy.
    """
    decision = RouteDecision(verdict=matrix.verdict)

    if matrix.verdict == "ADOPT":
        branch_parts = [f"{k}={v}" for k, v in matrix.branches.items()]
        decision.rationale = (
            f"Concept {matrix.concept_id or '(unknown)'} adopted. "
            f"Branch weights: {', '.join(branch_parts)}. "
            f"Confidence: {matrix.confidence}."
        )
        decision.next_steps = [
            "Proceed to implementation",
            "Finalise concept specification",
        ]

    elif matrix.verdict == "ADAPT":
        strategy = _deduce_adapt_strategy(matrix.heuristics)
        decision.adapt_strategy = strategy
        decision.rationale = (
            f"Concept {matrix.concept_id or '(unknown)'} requires adaptation. "
            f"Adapt strategy: {strategy}."
        )

        if strategy == "CONFLICT":
            decision.next_steps = [
                "Resolve adapter conflict between heuristics",
                "Review contradictory evidence",
            ]
        else:
            decision.next_steps = [
                "Apply adapter to reconcile heuristics",
            ]

    elif matrix.verdict == "REJECT":
        decision.blockers = _collect_blockers(matrix.heuristics)
        decision.rationale = (
            f"Concept {matrix.concept_id or '(unknown)'} rejected. "
            f"Blockers: {len(decision.blockers)} found."
        )
        decision.next_steps = [
            "Review blockers and consider rework",
        ]

    elif matrix.verdict == "DEFER":
        unsourced = _collect_unsourced_heuristics(matrix.heuristics)
        condition_parts = []
        if unsourced:
            condition_parts.append(
                f"Нет источников у {', '.join(sorted(unsourced))}"
            )
        decision.rationale = (
            f"Concept {matrix.concept_id or '(unknown)'} deferred. "
            f"{' '.join(condition_parts)}"
        )
        decision.next_steps = [
            "Gather sources for unsourced heuristics",
            "Re-evaluate after source collection",
        ]

    else:
        # PENDING or unknown — fallback
        decision.rationale = (
            f"Concept {matrix.concept_id or '(unknown)'} status: "
            f"{matrix.verdict}. No action taken."
        )
        decision.next_steps = []

    return decision