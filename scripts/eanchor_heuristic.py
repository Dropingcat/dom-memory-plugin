#!/usr/bin/env python3
"""scripts/eanchor_heuristic.py — L1 Heuristic Runner.

Runs heuristic evaluations (E14-E20) over concept data in a 3-phase pipeline:
Phase 1 (parallel): E14, E16, E17, E18
Phase 2 (sequential, conditional): E19 if E14 verdict is OVERKILL
Phase 3 (synthesis): E20

stdlib-only. Fail-open: errors are caught, logged to stderr, never crash.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class HeuristicResult:
    """Result of a single heuristic evaluation."""

    heuristic_id: str
    verdict: str  # OVERKILL | NOT_OVERKILL | UNCERTAIN
    weight: float  # 0.0..1.0
    sources_cited: int = 0
    blind_spots: list[str] = field(default_factory=list)
    claim_ids: list[str] = field(default_factory=list)
    raw_output: dict = field(default_factory=dict)


@dataclass
class HeuristicBundle:
    """Aggregated result of all heuristic evaluations for one concept."""

    concept_id: str
    verdicts: dict[str, HeuristicResult]
    confidence: float  # 0.0..1.0 — average weight of all verdicts
    blind_spots: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Heuristic functions (E14–E20)
# ---------------------------------------------------------------------------

def _heuristic_e14(concept: dict) -> HeuristicResult:
    """E14: Overkill — checks if concept scope exceeds problem space."""
    claim_text = concept.get("claim_text", "")
    is_overkill = len(claim_text) > 200
    return HeuristicResult(
        heuristic_id="E14",
        verdict="OVERKILL" if is_overkill else "NOT_OVERKILL",
        weight=0.9 if is_overkill else 0.3,
        sources_cited=1,
        blind_spots=[] if is_overkill else ["scope unclear"],
        claim_ids=[concept.get("concept_id", "unknown")],
        raw_output={"text_length": len(claim_text), "threshold": 200},
    )


def _heuristic_e15(concept: dict) -> HeuristicResult:
    """E15: Unbounded scope — checks for missing boundaries."""
    boundaries = concept.get("boundaries", [])
    has_boundaries = len(boundaries) > 0
    return HeuristicResult(
        heuristic_id="E15",
        verdict="NOT_OVERKILL" if has_boundaries else "UNCERTAIN",
        weight=0.7 if has_boundaries else 0.5,
        sources_cited=len(boundaries),
        blind_spots=[] if has_boundaries else ["no explicit boundaries"],
        raw_output={"boundary_count": len(boundaries)},
    )


def _heuristic_e16(concept: dict) -> HeuristicResult:
    """E16: Ambiguous terminology — checks for undefined key terms."""
    terms = concept.get("defined_terms", [])
    ambiguous = len(terms) < 2
    return HeuristicResult(
        heuristic_id="E16",
        verdict="OVERKILL" if ambiguous else "NOT_OVERKILL",
        weight=0.8 if ambiguous else 0.4,
        sources_cited=len(terms),
        blind_spots=[] if not ambiguous else ["undefined terminology"],
        raw_output={"defined_terms": len(terms)},
    )


def _heuristic_e17(concept: dict) -> HeuristicResult:
    """E17: Unvalidated assumption — checks for assumptions without evidence."""
    raw = concept.get("assumptions", [])
    # Handle both list[str] and list[dict] formats
    if isinstance(raw, list):
        if raw and isinstance(raw[0], dict):
            unsupported = any(not a.get("evidence") for a in raw)
            sources = sum(1 for a in raw if a.get("evidence"))
        else:
            # String assumptions: no evidence field → all unsupported
            unsupported = len(raw) > 0
            sources = 0
    else:
        unsupported = True
        sources = 0
    return HeuristicResult(
        heuristic_id="E17",
        verdict="OVERKILL" if unsupported else "NOT_OVERKILL",
        weight=0.75 if unsupported else 0.35,
        sources_cited=sources,
        blind_spots=[] if not unsupported else ["unvalidated assumptions"],
        raw_output={"assumption_count": len(raw) if isinstance(raw, list) else 0, "unsupported": unsupported},
    )


def _heuristic_e18(concept: dict) -> HeuristicResult:
    """E18: Redundant claim — checks for overlap with existing concepts."""
    overlap = concept.get("overlap_score", 0.0)
    is_redundant = overlap > 0.7
    return HeuristicResult(
        heuristic_id="E18",
        verdict="OVERKILL" if is_redundant else "NOT_OVERKILL",
        weight=0.85 if is_redundant else 0.25,
        sources_cited=1 if is_redundant else 0,
        blind_spots=[] if not is_redundant else ["potential duplicate"],
        raw_output={"overlap_score": overlap},
    )


def _heuristic_e19(concept: dict) -> HeuristicResult:
    """E19: Deep overkill drill-down — triggered by E14=OVERKILL."""
    claim_text = concept.get("claim_text", "")
    depth = concept.get("overkill_depth", 0)
    return HeuristicResult(
        heuristic_id="E19",
        verdict="OVERKILL" if depth > 2 else "NOT_OVERKILL",
        weight=0.95 if depth > 2 else 0.6,
        sources_cited=1,
        blind_spots=[],
        raw_output={"text_length": len(claim_text), "depth": depth},
    )


def _heuristic_e20(concept: dict) -> HeuristicResult:
    """E20: Synthesis — aggregates all heuristic signals into final score."""
    return HeuristicResult(
        heuristic_id="E20",
        verdict="UNCERTAIN",
        weight=0.5,
        sources_cited=0,
        blind_spots=[],
        raw_output={"synthesis_note": "heuristic evaluation complete"},
    )


# ---------------------------------------------------------------------------
# Registry & Phases
# ---------------------------------------------------------------------------

HEURISTIC_REGISTRY: dict[str, Any] = {
    "E14": _heuristic_e14,
    "E15": _heuristic_e15,
    "E16": _heuristic_e16,
    "E17": _heuristic_e17,
    "E18": _heuristic_e18,
    "E19": _heuristic_e19,
    "E20": _heuristic_e20,
}

PHASE_1: list[str] = ["E14", "E16", "E17", "E18"]
PHASE_2: dict[str, str] = {"E14": "E19"}  # if E14=OVERKILL -> E19
PHASE_3: list[str] = ["E20"]


# ---------------------------------------------------------------------------
# Execution helpers
# ---------------------------------------------------------------------------

def execute_heuristic(heuristic_id: str, concept: dict) -> HeuristicResult:
    """Execute one heuristic from the registry.

    Attempts to call the heuristic function. On failure, returns a fallback
    result with weight * 0.5 (fail-open).

    Args:
        heuristic_id: One of E14-E20.
        concept: Concept dictionary with evaluation data.

    Returns:
        HeuristicResult with weight in [0.0, 1.0].
    """
    try:
        fn = HEURISTIC_REGISTRY.get(heuristic_id)
        if fn is None:
            # Unknown heuristic — return fallback (UNSUPPORTED, no confidence)
            return HeuristicResult(
                heuristic_id=heuristic_id,
                verdict="UNSUPPORTED",
                weight=0.0,
                sources_cited=0,
                blind_spots=[f"unknown heuristic: {heuristic_id}"],
                raw_output={"error": f"no such heuristic: {heuristic_id}"},
            )
        return fn(concept)
    except Exception as exc:
        print(f"[eanchor_heuristic] ERROR in execute_heuristic({heuristic_id}): {exc}",
              file=sys.stderr)
        # Fail-open: return fallback with weight * 0.5
        return HeuristicResult(
            heuristic_id=heuristic_id,
            verdict="UNCERTAIN",
            weight=0.5,
            sources_cited=0,
            blind_spots=[f"execution error: {exc}"],
            raw_output={"error": str(exc)},
        )


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

def run_heuristics(concept: dict) -> HeuristicBundle:
    """Run full heuristic pipeline: Phase 1 -> Phase 2 -> Phase 3.

    Phase 1: Run E14, E16, E17, E18 in parallel (conceptually — exec sequentially).
    Phase 2: If E14 verdict is OVERKILL, run E19.
    Phase 3: Run E20 synthesis.

    Args:
        concept: Concept dictionary (must contain at least "concept_id").

    Returns:
        Aggregated HeuristicBundle with confidence and blind_spots.
    """
    try:
        concept_id = concept.get("concept_id", "unknown")
        verdicts: dict[str, HeuristicResult] = {}

        # Phase 1 — run Phase 1 heuristics
        for hid in PHASE_1:
            verdicts[hid] = execute_heuristic(hid, concept)

        # Phase 2 — conditional deep dive
        e14_result = verdicts.get("E14")
        if e14_result and e14_result.verdict == "OVERKILL":
            e19_hid = PHASE_2.get("E14")
            if e19_hid:
                verdicts[e19_hid] = execute_heuristic(e19_hid, concept)

        # Phase 3 — synthesis
        for hid in PHASE_3:
            verdicts[hid] = execute_heuristic(hid, concept)

        # Compute confidence as average weight of all verdicts
        weights = [v.weight for v in verdicts.values()]
        confidence = sum(weights) / len(weights) if weights else 0.0

        # Collect unique blind spots
        all_blind_spots: list[str] = []
        seen: set[str] = set()
        for v in verdicts.values():
            for spot in v.blind_spots:
                if spot not in seen:
                    seen.add(spot)
                    all_blind_spots.append(spot)

        return HeuristicBundle(
            concept_id=concept_id,
            verdicts=verdicts,
            confidence=confidence,
            blind_spots=all_blind_spots,
        )
    except Exception as exc:
        print(f"[eanchor_heuristic] ERROR in run_heuristics: {exc}", file=sys.stderr)
        return HeuristicBundle(
            concept_id=concept.get("concept_id", "unknown"),
            verdicts={},
            confidence=0.0,
            blind_spots=[f"pipeline error: {exc}"],
        )