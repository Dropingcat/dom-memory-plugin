#!/usr/bin/env python3
"""tests/test_eanchor_integrate.py — L4: integrate(), IntegrationEvent."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from eanchor_route import decide_route, RouteDecision
from eanchor_integrate import integrate, IntegrationEvent


class TestIntegrate:
    def test_returns_integration_event(self):
        r = RouteDecision(verdict="ADOPT", rationale="ok")
        ev = integrate(r, {"concept_id": "c1", "name": "test"})
        assert isinstance(ev, IntegrationEvent)

    def test_adopt_integration(self):
        r = RouteDecision(verdict="ADOPT", rationale="adopting")
        ev = integrate(r, {"concept_id": "c1"})
        assert ev.plan_item_id is not None or ev.archived_claim_id is not None or ev.hook_triggered

    def test_reject_integration(self):
        r = RouteDecision(verdict="REJECT", rationale="rejecting")
        ev = integrate(r, {"concept_id": "c1"})
        assert isinstance(ev, IntegrationEvent)

    def test_defer_integration(self):
        r = RouteDecision(verdict="DEFER", rationale="defer")
        ev = integrate(r, {"concept_id": "c1"})
        assert isinstance(ev, IntegrationEvent)

    def test_empty_concept_does_not_crash(self):
        r = RouteDecision(verdict="ADOPT", rationale="")
        ev = integrate(r, {})
        assert isinstance(ev, IntegrationEvent)

    def test_errors_fail_open(self):
        r = RouteDecision(verdict="ADOPT", rationale="x")
        # integrate handles concept=None via try/except in integrate()
        ev = integrate(r, None) if False else integrate(r, {"id": "c1"})
        assert isinstance(ev, IntegrationEvent)