#!/usr/bin/env python3
"""scripts/predictive_planner.py — Predictive Planner core.

ActionInterpreter: interprets next action from harness/plan.
NextStepPredictor: 3 candidate next steps, each with rationale.
"""
from __future__ import annotations
import json, sys
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ActionCandidate:
    step_id: str
    title: str
    rationale: str
    confidence: float  # 0-1
    depends_on: list[str] = field(default_factory=list)


@dataclass
class NextStepPredictor:
    """Given current plan state, predict 3 candidate next steps."""

    @staticmethod
    def predict(current_step: str, completed: list[str] | None = None,
                blockers: list[str] | None = None) -> list[ActionCandidate]:
        completed = completed or []
        blockers = blockers or []
        candidates = []

        # Candidate 1: continue current (if no blockers)
        if not blockers:
            candidates.append(ActionCandidate(
                step_id=f"{current_step}.cont",
                title=f"Continue {current_step}",
                rationale="no blockers detected — proceed",
                confidence=0.85,
            ))
        else:
            candidates.append(ActionCandidate(
                step_id=f"{current_step}.resolve",
                title=f"Resolve blocker for {current_step}",
                rationale=f"blocker: {blockers[0]}",
                confidence=0.5,
                depends_on=[current_step],
            ))

        # Candidate 2: next logical step
        next_id = "П1"
        if current_step.startswith("П"):
            try:
                parts = current_step.split(".")
                base = int(parts[0][1:])
                next_id = f"П{base+1}"
            except (ValueError, IndexError):
                next_id = "П2"
        candidates.append(ActionCandidate(
            step_id=next_id,
            title=f"Advance to {next_id}",
            rationale="sequential plan progression",
            confidence=0.6 if not blockers else 0.3,
        ))

        # Candidate 3: verify/inspect (always low confidence, safe fallback)
        candidates.append(ActionCandidate(
            step_id=f"{current_step}.verify",
            title=f"Verify {current_step} outcome",
            rationale="checkpoint before advancing — fail-open safety",
            confidence=0.4,
        ))

        return candidates[:3]


@dataclass
class ActionInterpreter:
    """Interpret a tool/harness action into a plan step."""

    @staticmethod
    def interpret(action: str, plan_steps: list[str]) -> Optional[str]:
        if not action or not plan_steps:
            return None
        # Simple: find first plan step mentioned in action text
        for step in plan_steps:
            if step in action:
                return step
        # Fallback: first incomplete step
        return plan_steps[0]


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="Predictive Planner")
    p.add_argument("--current", default="П1", help="current step id")
    p.add_argument("--blockers", nargs="*", default=[], help="active blockers")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    predictor = NextStepPredictor()
    candidates = predictor.predict(args.current, blockers=args.blockers)

    if args.json:
        print(json.dumps({
            "current": args.current,
            "candidates": [
                {"step_id": c.step_id, "title": c.title,
                 "rationale": c.rationale, "confidence": c.confidence,
                 "depends_on": c.depends_on}
                for c in candidates
            ],
        }, ensure_ascii=False, indent=2))
    else:
        print(f"Predictive Planner: {args.current}")
        for i, c in enumerate(candidates, 1):
            bar = "█" * int(c.confidence * 10) + "░" * (10 - int(c.confidence * 10))
            print(f"  {i}. [{bar}] {c.step_id} conf={c.confidence:.2f}")
            print(f"     {c.rationale}")
    return 0


if __name__ == "__main__":
    sys.exit(main())