#!/usr/bin/env python3
"""scripts/eanchor_weight.py — L2 Weight Matrix Builder.

Builds a consolidated WeightMatrix from a HeuristicBundle, computing branch
weights (A_taxonomy, B_architecture, C_research) and deriving a verdict.

Branch formulas (weighted average with coefficient renormalization):
  Branch A = avg(E14·0.7 + E19·0.3)
  Branch B = avg(E15·0.6 + E18·0.4)
  Branch C = avg(E16·0.3 + E17·0.3 + 0.4)

Verdict rules:
  A > 0.7           → ADOPT
  0.4 ≤ A ≤ 0.7
    ∧ B > 0.5       → ADAPT
  A < 0.4 ∧ B < 0.5 → REJECT
  else              → DEFER
  empty bundle      → PENDING

stdlib-only. Fail-open: missing heuristics renormalise coefficients, never crash.
"""
from __future__ import annotations

import sys
import warnings
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# JSON Schema for WeightMatrix
# ---------------------------------------------------------------------------

WEIGHT_MATRIX_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "schema_version": {"type": "string"},
        "concept_id": {"type": "string"},
        "heuristics": {
            "type": "object",
            "patternProperties": {
                "^E(14|15|16|17|18|19|20)$": {
                    "type": "object",
                    "properties": {
                        "weight": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                        "verdict": {"type": "string"},
                        "sources_cited": {"type": "integer", "minimum": 0},
                        "blind_spots": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["weight", "verdict"],
                },
            },
        },
        "branches": {
            "type": "object",
            "properties": {
                "A_taxonomy": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                "B_architecture": {"type": "number", "minimum": 0.0, "maximum": 1.0},
                "C_research": {"type": "number", "minimum": 0.0, "maximum": 1.0},
            },
            "required": ["A_taxonomy", "B_architecture", "C_research"],
        },
        "verdict": {
            "type": "string",
            "enum": ["ADOPT", "ADAPT", "DEFER", "REJECT", "PENDING"],
        },
        "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
    },
    "required": [
        "schema_version", "concept_id", "heuristics",
        "branches", "verdict", "confidence",
    ],
}

# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

VALID_VERDICTS: frozenset[str] = frozenset({
    "ADOPT", "ADAPT", "DEFER", "REJECT", "PENDING",
})


@dataclass
class WeightMatrix:
    """Consolidated weight matrix for a concept evaluation."""

    schema_version: str = "1.0"
    concept_id: str = ""
    heuristics: dict[str, dict] = field(default_factory=dict)
    branches: dict[str, float] = field(default_factory=lambda: {
        "A_taxonomy": 0.0,
        "B_architecture": 0.0,
        "C_research": 0.0,
    })
    verdict: str = "PENDING"
    confidence: float = 0.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def clamp(value: float, lo: float = 0.0, hi: float = 1.0) -> float:
    """Clamp *value* to [*lo*, *hi*], log warning if out of range."""
    if value < lo or value > hi:
        warnings.warn(
            f"clamp: value {value} is outside [{lo}, {hi}]; clamping",
            RuntimeWarning,
            stacklevel=2,
        )
    return max(lo, min(hi, value))


def _branch_weight(
    bundle: "HeuristicBundle",  # noqa: F821 — forward ref, never used at runtime
    heuristics: list[tuple[str, float]],
    constant: float | None = None,
    constant_coeff: float = 1.0,
) -> float:
    """Compute weighted-average branch weight.

    For each (heuristic_id, coefficient) in *heuristics*, looks up the
    heuristic in the bundle. Missing heuristics are silently skipped.
    The constant term (if provided) is always included.  Result is the
    sum of (weight * coefficient) divided by the sum of active coefficients.

    Returns 0.0 when no terms are active.
    """
    total: float = 0.0
    coeff_sum: float = 0.0

    for hid, coeff in heuristics:
        result = bundle.verdicts.get(hid)
        if result is not None:
            total += result.weight * coeff
            coeff_sum += coeff

    if constant is not None:
        total += constant * constant_coeff
        coeff_sum += constant_coeff

    return total / coeff_sum if coeff_sum > 0.0 else 0.0


def _compute_verdict(a: float, b: float, has_any_heuristic: bool) -> str:
    """Derive verdict from branch weights.

    Args:
        a: A_taxonomy branch weight.
        b: B_architecture branch weight.
        has_any_heuristic: True when the bundle contained at least one verdict.

    Returns:
        One of ADOPT, ADAPT, DEFER, REJECT, PENDING.
    """
    if not has_any_heuristic:
        return "PENDING"

    if a > 0.7:
        return "ADOPT"
    if 0.4 <= a <= 0.7 and b > 0.5:
        return "ADAPT"
    if a < 0.4 and b < 0.5:
        return "REJECT"
    return "DEFER"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compute_weights(bundle: "HeuristicBundle") -> WeightMatrix:  # noqa: F821
    """Build a WeightMatrix from a HeuristicBundle.

    Args:
        bundle: Output of L1 heuristic pipeline.

    Returns:
        Populated WeightMatrix with branches, verdict, and confidence.
    """
    a = _branch_weight(bundle, [("E14", 0.7), ("E19", 0.3)])
    b = _branch_weight(bundle, [("E15", 0.6), ("E18", 0.4)])
    c = _branch_weight(bundle, [("E16", 0.3), ("E17", 0.3)], constant=0.4)

    has_any = len(bundle.verdicts) > 0
    verdict = _compute_verdict(a, b, has_any)

    # Build heuristics dict for the matrix
    heuristics_dict: dict[str, dict] = {}
    for hid, result in bundle.verdicts.items():
        heuristics_dict[hid] = {
            "weight": result.weight,
            "verdict": result.verdict,
            "sources_cited": result.sources_cited,
            "blind_spots": list(result.blind_spots),
        }

    return WeightMatrix(
        schema_version="1.0",
        concept_id=bundle.concept_id,
        heuristics=heuristics_dict,
        branches={
            "A_taxonomy": round(a, 6),
            "B_architecture": round(b, 6),
            "C_research": round(c, 6),
        },
        verdict=verdict,
        confidence=bundle.confidence,
    )


def validate_matrix(matrix: WeightMatrix) -> list[str]:
    """Validate a WeightMatrix and return a list of error messages.

    Checks:
        - verdict is one of the valid set
        - branch values are in [0.0, 1.0]
        - confidence is in [0.0, 1.0]
        - each heuristic weight is in [0.0, 1.0]

    Returns:
        List of error messages (empty if valid).
    """
    errors: list[str] = []

    if matrix.verdict not in VALID_VERDICTS:
        errors.append(
            f"Invalid verdict: '{matrix.verdict}'. "
            f"Must be one of {sorted(VALID_VERDICTS)}"
        )

    for name, val in matrix.branches.items():
        if not (0.0 <= val <= 1.0):
            errors.append(
                f"Branch '{name}' out of range: {val} (expected [0.0, 1.0])"
            )

    if not (0.0 <= matrix.confidence <= 1.0):
        errors.append(
            f"Confidence out of range: {matrix.confidence} (expected [0.0, 1.0])"
        )

    for hid, hdata in matrix.heuristics.items():
        weight = hdata.get("weight")
        if weight is not None and not (0.0 <= weight <= 1.0):
            errors.append(
                f"Heuristic '{hid}' weight out of range: {weight} "
                f"(expected [0.0, 1.0])"
            )

    return errors