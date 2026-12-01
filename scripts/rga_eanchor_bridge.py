#!/usr/bin/env python3
"""scripts/rga_eanchor_bridge.py — соединяет RGA v2 Execution Contract + E-Anchor Engine.

Pipeline:
  RGA structured extraction ──► L0 trigger ──► L1 heuristics ──► L2 weights ──► L3 route ──► L4 integrate
         │                        │              │                │              │              │
    Subject/Action/           ConceptCandidate  HeuristicBundle  WeightMatrix  RouteDecision  IntegrationEvent
    Mechanism/Goal                                                              ADOPT/ADAPT/
    evidence_search                                                             DEFER/REJECT
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from typing import Optional

from eanchor_trigger import detect_spec_variant, ConceptCandidate
from eanchor_heuristic import run_heuristics, HeuristicBundle
from eanchor_weight import compute_weights, WeightMatrix
from eanchor_route import decide_route, RouteDecision
from eanchor_integrate import integrate, IntegrationEvent
try:
    from eanchor_audit import audit_pipeline
except ImportError:
    audit_pipeline = None
from eanchor_orchestrator import MODES


@dataclass
class RGAExtraction:
    """Output from RGA v2 structured extraction + evidence."""
    assertion: str
    subject: str
    action: str
    mechanism: str
    implicit_goal: str
    missing_terms: list[str]
    evidence_found: bool
    evidence_tool: str


def bridge(extraction: RGAExtraction, mode: str = "full") -> dict:
    """Run RGA-extracted data through full E-Anchor pipeline.

    Steps:
      1. L0: Create ConceptCandidate from RGA extraction
      2. L1: Run heuristics (E14-E20) with evidence context
      3. L2: Compute weight matrix
      4. L3: Decide route
      5. L4: Integrate (if mode allows)
      6. Collect trace
    """
    trace = {
        "assertion": extraction.assertion,
        "mode": mode,
        "steps": {},
    }

    # L0: Trigger
    candidate = ConceptCandidate(
        concept_id=f"bridge_{hash(extraction.assertion) % 1000000:06x}",
        name=extraction.subject or extraction.assertion[:40],
        source_ref=extraction.evidence_tool if extraction.evidence_found else None,
        purpose="spec_variant",
        claim_text=extraction.assertion,
        project_context={
            "subject": extraction.subject,
            "action": extraction.action,
            "mechanism": extraction.mechanism,
            "missing_terms": extraction.missing_terms,
            "evidence_found": extraction.evidence_found,
        },
    )

    # Alternative: create directly from assertion if spec_variant not available
    claim_props = {
        "purpose": "spec_variant",
        "name": extraction.subject or extraction.assertion[:40],
        "source_ref": extraction.evidence_tool if extraction.evidence_found else None,
    }
    detected = detect_spec_variant(candidate.claim_text, claim_props)
    trace["steps"]["L0_trigger"] = {
        "detected": detected is not None,
        "candidate_id": detected.concept_id if detected else None,
    }

    if not detected:
        # Create synthetic candidate for bridge mode
        detected = candidate

    # L1: Heuristics (requires dict, not dataclass). E17 contract: assumptions MUST be list[dict].
    def _norm_assumptions(items):
        """Contract enforcement: list[str] -> list[dict] with 'evidence' key."""
        if not items:
            return []
        if isinstance(items[0], dict):
            return items
        return [{"text": str(x), "evidence": None} for x in items]

    concept_dict = {
        "concept_id": detected.concept_id,
        "name": detected.name,
        "source_ref": detected.source_ref,
        "purpose": detected.purpose,
        "claim_text": detected.claim_text,
        "boundaries": extraction.missing_terms,
        "defined_terms": [extraction.subject, extraction.action, extraction.mechanism],
        "assumptions": _norm_assumptions([extraction.evidence_tool] if extraction.evidence_found else []),
    }
    bundle = run_heuristics(concept_dict)
    trace["steps"]["L1_heuristics"] = {
        "heuristics": len(bundle.verdicts),
        "confidence": bundle.confidence,
    }

    # Determine max depth from mode
    # L2: Weights (skip in fast mode)
    weight_matrix = None
    if mode in ("full", "deep", "recheck"):
        weight_matrix = compute_weights(bundle)
        trace["steps"]["L2_weights"] = {
            "verdict": weight_matrix.verdict,
            "confidence": weight_matrix.confidence,
            "branches": weight_matrix.branches,
        }

    # L3: Route
    route = decide_route(weight_matrix or WeightMatrix())
    trace["steps"]["L3_route"] = {
        "verdict": route.verdict,
        "blockers": len(route.blockers),
    }

    # L4: Integrate (skip in fast/recheck)
    integration = None
    if mode in ("full", "deep"):
        integration = integrate(route, concept_dict)
        trace["steps"]["L4_integrate"] = {
            "integrated": bool(integration.plan_item_id or integration.archived_claim_id),
            "events": 1 if (integration.plan_item_id or integration.archived_claim_id) else 0,
            "plan_item": integration.plan_item_id,
        }

    # L5: Audit (deep mode only)
    if mode == "deep":
        try:
            from eanchor_audit import audit_pipeline as eanchor_audit_fn
            audit_result = eanchor_audit_fn({"confidence": bundle.confidence,
                                  "source_count": sum(r.sources_cited for r in bundle.verdicts.values()),
                                  "heuristics": bundle.verdicts,
                                  "route": route,
                                  "weight_matrix": weight_matrix or WeightMatrix()})
            trace["steps"]["L5_audit"] = {
                "integrity": getattr(audit_result, "integrity_score", 0.0),
                "escalate": getattr(audit_result, "requires_escalation", False),
                "gaps": len(getattr(audit_result, "gaps", [])),
            }
        except Exception:
            trace["steps"]["L5_audit"] = {"integrity": 0.0, "escalate": False, "gaps": 0}

    # Build final verdict
    final_verdict = route.verdict
    if route.verdict in ("DEFER", "PENDING") and bundle.confidence < 0.5:
        final_verdict = "RESEARCH_REQUIRED"

    trace["final_verdict"] = final_verdict
    trace["confidence"] = bundle.confidence

    return trace


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="RGA + E-Anchor bridge")
    p.add_argument("assertion", help="Assertion to evaluate")
    p.add_argument("--mode", default="full",
                   choices=["fast", "full", "deep", "recheck"])
    p.add_argument("--json", action="store_true")
    p.add_argument("--evidence-found", action="store_true",
                   help="Set if evidence was found in codebase")
    args = p.parse_args(argv)

    # Build RGA-style extraction
    extraction = RGAExtraction(
        assertion=args.assertion,
        subject=args.assertion.split(" should ")[0] if " should " in args.assertion else args.assertion.split()[0],
        action=args.assertion,
        mechanism="",
        implicit_goal="improve quality or reduce cost",
        missing_terms=[t for t in args.assertion.split() if t[0].isupper() and len(t) > 2],
        evidence_found=args.evidence_found,
        evidence_tool="grep" if args.evidence_found else "none",
    )

    result = bridge(extraction, mode=args.mode)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"RGA -> E-Anchor Bridge ({args.mode})")
        print(f"{'=' * 50}")
        print(f"Assertion: {args.assertion}")
        print(f"\nL0 Trigger:   {result['steps']['L0_trigger']['detected']}")
        print(f"L1 Heuristics: conf={result['steps']['L1_heuristics']['confidence']:.2f} "
              f"({result['steps']['L1_heuristics']['heuristics']} heuristics)")
        if result['steps'].get('L2_weights'):
            w = result['steps']['L2_weights']
            print(f"L2 Weights:   {w['verdict']} "
                  f"conf={w['confidence']:.2f} "
                  f"A={w['branches']['A_taxonomy']:.2f} "
                  f"B={w['branches']['B_architecture']:.2f} "
                  f"C={w['branches']['C_research']:.2f}")
        r = result['steps']['L3_route']
        print(f"L3 Route:     {r['verdict']} ({r['blockers']} blockers)")
        if result['steps'].get('L4_integrate'):
            i = result['steps']['L4_integrate']
            print(f"L4 Integrate: {i['integrated']} ({i['events']} events)")
        if result['steps'].get('L5_audit'):
            a = result['steps']['L5_audit']
            print(f"L5 Audit:     integrity={a['integrity']:.2f} "
                  f"escalate={a['escalate']} ({a['gaps']} gaps)")
        print(f"\nFinal: {result['final_verdict']} (conf={result['confidence']:.2f})")

    return 0


if __name__ == "__main__":
    sys.exit(main())