#!/usr/bin/env python3
"""scripts/eanchor_orchestrator.py — L0-L5 Orchestrator.

Main entry point that wires all E-Anchor modules together into a pipeline:

  L0: detect_spec_variant  (ConceptCandidate)
  L1: run_heuristics       (HeuristicBundle)
  L2: compute_weights      (WeightMatrix)     — skipped in fast/recheck
  L3: decide_route         (RouteDecision)
  L4: integrate            (IntegrationEvent) — skipped in fast
  L5: check escalation     (deep mode only)

Modes:
  fast:   L0 → L1 → L3  (skip L2, L4)
  full:   L0 → L1 → L2 → L3 → L4
  deep:   L0 → L1 → L2 → L3 → L4 → L5
  recheck: L0 → L1 → L2 → L3 (no L4)

stdlib-only. Fail-open: pipeline errors never crash, return partial traces.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any

from eanchor_trigger import detect_spec_variant, ConceptCandidate
from eanchor_heuristic import run_heuristics, HeuristicBundle
from eanchor_weight import compute_weights, WeightMatrix
from eanchor_route import decide_route, RouteDecision
from eanchor_integrate import integrate, IntegrationEvent
from block_router import classify_block

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MODES: dict[str, int] = {"fast": 3, "full": 4, "deep": 5, "recheck": 3}

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class AnchorTrace:
    """Complete trace through all pipeline layers."""

    mode: str = "full"
    concept: ConceptCandidate | None = None
    bundle: HeuristicBundle | None = None
    matrix: WeightMatrix | None = None
    decision: RouteDecision | None = None
    integration: IntegrationEvent | None = None
    trace_id: str = ""


# ---------------------------------------------------------------------------
# Pipeline helpers
# ---------------------------------------------------------------------------


def _make_concept_dict(
    concept_id: str,
    claim_text: str,
    name: str = "unknown",
    purpose: str = "spec_variant",
    source_ref: str | None = None,
    **extra: Any,
) -> dict:
    """Build a concept dict from pipeline inputs."""
    d: dict[str, Any] = {
        "concept_id": concept_id,
        "name": name,
        "purpose": purpose,
        "claim_text": claim_text,
        "source_ref": source_ref,
        "project_context": {},
        "boundaries": [],
        "defined_terms": [],
        "assumptions": [],
        "overlap_score": 0.0,
        "overkill_depth": 0,
    }
    # Apply any extras from kwargs
    for k, v in extra.items():
        if not k.startswith("_"):
            d[k] = v
    return d


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


def run_pipeline(
    concept_dict: dict,
    mode: str = "full",
) -> AnchorTrace:
    """Run E-Anchor pipeline through L0-L5.

    Args:
        concept_dict: Concept dictionary (must contain at least "claim_text"
            and "concept_id"). Other keys like "purpose", "name", "source_ref",
            "boundaries", "defined_terms", "assumptions", "overlap_score",
            "overkill_depth" are consumed by individual layers.
        mode: Pipeline depth — "fast", "full", "deep", or "recheck".

    Returns:
        AnchorTrace with fields populated according to mode.
    """
    trace_id = f"trace:{uuid.uuid4().hex[:12]}"
    trace = AnchorTrace(mode=mode, trace_id=trace_id)

    if mode not in MODES:
        trace.decision = RouteDecision(
            verdict="PENDING",
            rationale=f"Unknown mode: {mode}",
        )
        return trace

    try:
        # ---- L0: Block type classification ----
        block_type = classify_block(concept_dict.get("claim_text", ""))
        concept_dict["_block_type"] = block_type

        # ---- L0: Create ConceptCandidate ----
        claim_props = {
            "purpose": concept_dict.get("purpose", ""),
            "name": concept_dict.get("name", "unknown"),
            "source_ref": concept_dict.get("source_ref"),
            "concept_id": concept_dict.get("concept_id", str(uuid.uuid4())[:8]),
            "project_context": concept_dict.get("project_context", {}),
        }
        candidate = detect_spec_variant(
            concept_dict.get("claim_text"), claim_props,
        )

        if candidate is None:
            # Non-spec-variant or empty — create a minimal candidate anyway
            trace.concept = ConceptCandidate(
                concept_id=concept_dict.get("concept_id", str(uuid.uuid4())[:8]),
                name=concept_dict.get("name", "unknown"),
                source_ref=concept_dict.get("source_ref"),
                purpose=concept_dict.get("purpose", ""),
                claim_text=concept_dict.get("claim_text", ""),
                project_context=concept_dict.get("project_context", {}),
            )
        else:
            trace.concept = candidate

        # ---- L1: run_heuristics ----
        trace.bundle = run_heuristics(concept_dict)

        # ---- L2: compute_weights ----
        if mode in ("full", "deep"):
            trace.matrix = compute_weights(trace.bundle)
        elif mode == "recheck":
            trace.matrix = compute_weights(trace.bundle)

        # ---- L3: decide_route ----
        if trace.matrix is not None:
            trace.decision = decide_route(trace.matrix)
        else:
            # fast mode — build a decision from heuristic bundle without matrix
            trace.decision = _decision_from_bundle(trace.concept, trace.bundle)

        # ---- L4: integrate ----
        if mode in ("full", "deep") and trace.decision is not None:
            trace.integration = integrate(trace.decision, concept_dict)

        # ---- L5: escalation check — deep mode only ----
        if mode == "deep" and trace.decision is not None:
            if trace.decision.verdict == "REJECT":
                trace.integration = _escalate_reject(trace)

    except Exception as exc:
        print(f"[eanchor_orchestrator] ERROR in run_pipeline: {exc}",
              file=sys.stderr)
        # Fail-open — return partial trace

    return trace


def _decision_from_bundle(
    concept: ConceptCandidate | None,
    bundle: HeuristicBundle | None,
) -> RouteDecision:
    """Produce a placeholder decision for fast mode (no WeightMatrix)."""
    if bundle is None or not bundle.verdicts:
        return RouteDecision(
            verdict="PENDING",
            rationale=f"Fast-mode decision for {concept.name if concept else 'unknown'} "
                      f"with no heuristic data",
            next_steps=["Run full pipeline for detailed analysis"],
        )

    # Use heuristic confidence to pick a rough verdict
    confidence = bundle.confidence
    if confidence > 0.7:
        verdict = "ADOPT"
    elif confidence > 0.4:
        verdict = "ADAPT"
    else:
        verdict = "DEFER"

    return RouteDecision(
        verdict=verdict,
        rationale=(
            f"Fast-mode decision for {concept.name if concept else 'unknown'}. "
            f"Heuristic confidence: {confidence:.2f}. "
            f"Run full or deep mode for detailed analysis."
        ),
        next_steps=["Run full or deep mode for weighted matrix analysis"],
    )


def _escalate_reject(trace: AnchorTrace) -> IntegrationEvent:
    """Deep-mode escalation: add escalation note to integration event."""
    decision = trace.decision
    if decision is None:
        return IntegrationEvent(errors=["escalation: no decision to escalate"])

    blockers = decision.blockers
    return IntegrationEvent(
        plan_item_id=(
            trace.integration.plan_item_id
            if trace.integration and trace.integration.plan_item_id
            else None
        ),
        archived_claim_id=(
            trace.integration.archived_claim_id
            if trace.integration and trace.integration.archived_claim_id
            else None
        ),
        hook_triggered=False,
        errors=[f"REJECT escalated: {len(blockers)} blockers require human review"]
        + ([f"  - {b}" for b in blockers] if blockers else []),
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the CLI."""
    parser = argparse.ArgumentParser(
        description="E-Anchor Engine — L0-L5 concept evaluation pipeline",
    )
    parser.add_argument(
        "--concept-id", default=None,
        help="Concept identifier (auto-generated if omitted)",
    )
    parser.add_argument(
        "--claim-id", default=None,
        help="Claim identifier (alternative to --concept-id)",
    )
    parser.add_argument(
        "--claim-text", default="",
        help="Raw claim text (required)",
    )
    parser.add_argument(
        "--name", default="unknown",
        help="Concept name",
    )
    parser.add_argument(
        "--purpose", default="spec_variant",
        help="Claim purpose (default: spec_variant)",
    )
    parser.add_argument(
        "--source-ref", default=None,
        help="Source reference for the claim",
    )
    parser.add_argument(
        "--mode", choices=sorted(MODES.keys()), default="full",
        help=f"Pipeline mode (default: full). Modes: {', '.join(sorted(MODES.keys()))}",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Output results as JSON",
    )
    return parser


def _trace_to_dict(trace: AnchorTrace) -> dict:
    """Convert an AnchorTrace to a JSON-serializable dict."""
    result: dict[str, Any] = {
        "mode": trace.mode,
        "trace_id": trace.trace_id,
    }

    # Concept
    if trace.concept is not None:
        result["concept"] = {
            "concept_id": trace.concept.concept_id,
            "name": trace.concept.name,
            "purpose": trace.concept.purpose,
            "source_ref": trace.concept.source_ref,
        }
    else:
        result["concept"] = None

    # Bundle summary
    if trace.bundle is not None:
        result["bundle"] = {
            "concept_id": trace.bundle.concept_id,
            "confidence": trace.bundle.confidence,
            "verdicts": {
                hid: {
                    "verdict": r.verdict,
                    "weight": r.weight,
                    "sources_cited": r.sources_cited,
                }
                for hid, r in trace.bundle.verdicts.items()
            },
            "blind_spots": list(trace.bundle.blind_spots),
        }
    else:
        result["bundle"] = None

    # Matrix
    if trace.matrix is not None:
        result["matrix"] = asdict(trace.matrix)
    else:
        result["matrix"] = None

    # Decision
    if trace.decision is not None:
        result["decision"] = asdict(trace.decision)
    else:
        result["decision"] = None

    # Integration
    if trace.integration is not None:
        result["integration"] = asdict(trace.integration)
    else:
        result["integration"] = None

    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list (defaults to sys.argv[1:]).

    Returns:
        Exit code (0 on success, 1 on error).
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    # Determine concept_id
    concept_id = args.concept_id or args.claim_id or f"cli:{uuid.uuid4().hex[:8]}"

    # Build concept dict
    concept_dict = _make_concept_dict(
        concept_id=concept_id,
        claim_text=args.claim_text,
        name=args.name,
        purpose=args.purpose,
        source_ref=args.source_ref,
    )

    # Run pipeline
    trace = run_pipeline(concept_dict, mode=args.mode)

    # Output
    if args.json:
        print(json.dumps(_trace_to_dict(trace), indent=2, ensure_ascii=False))
    else:
        _print_human(trace)

    return 0


def _print_human(trace: AnchorTrace) -> None:
    """Print a human-readable pipeline summary."""
    print(f"E-Anchor Pipeline — mode={trace.mode}  trace_id={trace.trace_id}")
    print()
    if trace.concept:
        print(f"  L0 Concept:  {trace.concept.name} ({trace.concept.concept_id})")
        print(f"    purpose={trace.concept.purpose}  source={trace.concept.source_ref}")
    else:
        print("  L0 Concept:  MISSING")
    print()
    if trace.bundle:
        n_h = len(trace.bundle.verdicts)
        print(f"  L1 Heuristics:  {n_h} heuristics, confidence={trace.bundle.confidence:.4f}")
        spots = trace.bundle.blind_spots
        if spots:
            print(f"    blind_spots:  {', '.join(spots)}")
    else:
        print("  L1 Heuristics:  MISSING")
    print()
    if trace.matrix:
        print(f"  L2 Matrix:  verdict={trace.matrix.verdict}  confidence={trace.matrix.confidence:.4f}")
        branches = trace.matrix.branches
        print(f"    branches:  A={branches['A_taxonomy']:.4f}  B={branches['B_architecture']:.4f}  C={branches['C_research']:.4f}")
    else:
        print("  L2 Matrix:  SKIPPED")
    print()
    if trace.decision:
        print(f"  L3 Decision:  verdict={trace.decision.verdict}")
        print(f"    rationale:  {trace.decision.rationale}")
        steps = trace.decision.next_steps
        if steps:
            print(f"    next_steps:  {'; '.join(steps)}")
        if trace.decision.blockers:
            print(f"    blockers ({len(trace.decision.blockers)}):")
            for b in trace.decision.blockers:
                print(f"      - {b}")
        if trace.decision.adapt_strategy:
            print(f"    adapt_strategy:  {trace.decision.adapt_strategy}")
    else:
        print("  L3 Decision:  MISSING")
    print()
    if trace.integration:
        print(f"  L4 Integration:  hook={trace.integration.hook_triggered}")
        if trace.integration.plan_item_id:
            print(f"    plan_item_id:  {trace.integration.plan_item_id}")
        if trace.integration.archived_claim_id:
            print(f"    archived_claim_id:  {trace.integration.archived_claim_id}")
        if trace.integration.errors:
            print(f"    errors ({len(trace.integration.errors)}):")
            for e in trace.integration.errors:
                print(f"      - {e}")
    else:
        print("  L4 Integration:  SKIPPED")


if __name__ == "__main__":
    sys.exit(main())