#!/usr/bin/env python3
"""scripts/eanchor_integrate.py — L4 Integration Handler.

Consumes a RouteDecision from L3 and produces an IntegrationEvent.

Verdict actions:
  ADOPT / ADAPT  → creates a DOM claim → plan_item_id, hook_triggered=True
  REJECT         → creates an archived claim → archived_claim_id
  DEFER          → no plan_item_id, no archived_claim_id
  PENDING/other  → no action, error recorded

stdlib-only. Fail-open.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass
class IntegrationEvent:
    """Result of integrating a RouteDecision into the DOM ledger."""

    plan_item_id: str | None = None
    archived_claim_id: str | None = None
    hook_triggered: bool = False
    errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# DOM claim interface (simulated)
# ---------------------------------------------------------------------------


def call_dom_claim(
    plan_task: str,
    type_: str,
    text: str,
    purpose: str,
    **kwargs: Any,
) -> dict:
    """Write a claim to the DOM ledger.

    This is an interface stub — the actual MCP call is made by the
    Controller (supervisor) process.  Here we return a simulated
    response with a generated claim ID.

    Args:
        plan_task: Name of the plan task this claim belongs to.
        type_: Claim type (e.g. "decision", "archive").
        text: Claim body text.
        purpose: Why this claim is being recorded.
        **kwargs: Additional claim fields.

    Returns:
        Simulated dict with claim_id, e.g. {"claim_id": "sim:..."}.
    """
    _ = plan_task, type_, text, purpose, kwargs  # mark as used (stub)
    return {"claim_id": f"sim:{uuid.uuid4().hex[:12]}"}


# ---------------------------------------------------------------------------
# Integration functions
# ---------------------------------------------------------------------------


def integrate_adopt(decision: "RouteDecision", concept: dict) -> IntegrationEvent:  # noqa: F821
    """ADOPT/ADAPT: record decision as a DOM claim and return event.

    Returns event with plan_item_id set and hook_triggered=True.
    """
    claim = call_dom_claim(
        plan_task="adopt",
        type_="decision",
        text=decision.rationale,
        purpose=f"ADOPT/ADAPT integration for concept {concept.get('id', '?')}",
    )
    return IntegrationEvent(
        plan_item_id=claim["claim_id"],
        hook_triggered=True,
    )


def integrate_reject(decision: "RouteDecision", concept: dict) -> IntegrationEvent:  # noqa: F821
    """REJECT: archive the decision claim and return event.

    Returns event with archived_claim_id set and hook_triggered=False.
    """
    claim = call_dom_claim(
        plan_task="reject",
        type_="archive",
        text=decision.rationale,
        purpose=f"REJECT archive for concept {concept.get('id', '?')}",
    )
    return IntegrationEvent(
        archived_claim_id=claim["claim_id"],
        hook_triggered=False,
    )


def integrate_defer(decision: "RouteDecision", concept: dict) -> IntegrationEvent:  # noqa: F821
    """DEFER: record deferral intent.

    Returns event with no plan_item_id, no archived_claim_id, and
    hook_triggered=False.
    """
    _ = concept  # used for interface consistency; not stored
    return IntegrationEvent(
        errors=[],
    )


# ---------------------------------------------------------------------------
# Main dispatcher
# ---------------------------------------------------------------------------


def integrate(decision: "RouteDecision", concept: dict) -> IntegrationEvent:  # noqa: F821
    """Dispatch integration based on the verdict in RouteDecision.

    Args:
        decision: RouteDecision from L3.
        concept: Concept dictionary (must have at least "id").

    Returns:
        IntegrationEvent matching the verdict.
    """
    verdict = decision.verdict

    if verdict in ("ADOPT", "ADAPT"):
        return integrate_adopt(decision, concept)

    if verdict == "REJECT":
        return integrate_reject(decision, concept)

    if verdict == "DEFER":
        return integrate_defer(decision, concept)

    # PENDING or unknown — no action, record error
    return IntegrationEvent(
        errors=[f"Unhandled verdict: {verdict}"],
    )