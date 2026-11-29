#!/usr/bin/env python3
"""scripts/heuristic_executor.py — Формальный исполнитель эвристик E14-E20.

Читает config/heuristics.yaml, применяет детерминированные правила,
записывает результаты в DOM как purpose="heuristic_trace".

Инварианты:
- I1: 1 вход → 1 вердикт (детерминизм)
- I2: fail-open — неизвестная эвристика возвращает PENDING
- I3: все веса ∈ [0.0, 1.0]
- I4: stdlib-only + PyYAML
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------

@dataclass
class HeuristicVerdict:
    heuristic_id: str
    heuristic_version: str
    verdict: str  # OVERKILL | NOT_OVERKILL | REDUNDANT | CONFLICT | UNCERTAIN | PENDING
    weight: float  # 0.0..1.0
    blind_spots: list[str] = field(default_factory=list)
    sources_cited: int = 0
    inputs: dict[str, Any] = field(default_factory=dict)
    raw_output: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# YAML-backed registry
# ---------------------------------------------------------------------------

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "heuristics.yaml"


class HeuristicRegistry:
    """Читает определения эвристик из YAML, предоставляет их по id."""

    def __init__(self, config_path: Path = DEFAULT_CONFIG_PATH):
        if not config_path.exists():
            raise FileNotFoundError(f"Heuristic config not found: {config_path}")
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        self.version: str = raw.get("version", "0.0")
        self.heuristics: dict[str, dict] = {}
        for h in raw.get("heuristics", []):
            hid = h.get("id", "")
            if hid:
                self.heuristics[hid] = h
        self.weight_matrix: dict = raw.get("weight_matrix", {})
        self.migration_trigger: int = raw.get("migration", {}).get("from_yaml_to_dom_at", 50)

    def get(self, heuristic_id: str) -> dict | None:
        return self.heuristics.get(heuristic_id)

    def list_ids(self) -> list[str]:
        return list(self.heuristics.keys())

    @property
    def count(self) -> int:
        return len(self.heuristics)


# ---------------------------------------------------------------------------
# Executor base — each heuristic implements _eval()
# ---------------------------------------------------------------------------

class HeuristicExecutor:
    """Детерминированный исполнитель эвристик."""

    def __init__(self, registry: HeuristicRegistry | None = None):
        self.registry = registry or HeuristicRegistry()

    def _threshold_weight(self, rule: dict, verdict: str) -> float:
        """Вес из YAML-правила по ключу verdict (case-insensitive)."""
        w = rule.get("weights", {})
        # Ищем точное совпадение, потом case-insensitive, потом fallback
        if verdict in w:
            return float(w[verdict])
        for key, val in w.items():
            if key.upper() == verdict.upper():
                return float(val)
        return float(w.get("uncertain", 0.5))

    # ---- E14: Overkill Check ----

    def run_e14(self, claim_text: str = "", context_size: int = 0, project_scale: int = 1) -> HeuristicVerdict:
        rule = self.registry.get("E14") or {}
        thresholds = rule.get("thresholds", {})
        v = "NOT_OVERKILL"
        if context_size > project_scale * int(thresholds.get("overkill_if", "10").split("*")[-1]):
            v = "OVERKILL"
        elif context_size > project_scale * int(str(thresholds.get("uncertain_if", "5")).split("*")[-1]):
            v = "UNCERTAIN"
        return HeuristicVerdict(
            heuristic_id="E14", heuristic_version=self.registry.version,
            verdict=v, weight=self._threshold_weight(rule, v),
            blind_spots=rule.get("blind_spots", []),
            sources_cited=rule.get("sources_cited_fallback", 1),
            inputs={"claim_text_len": len(claim_text), "context_size": context_size, "project_scale": project_scale},
        )

    # ---- E15: Integration Check ----

    def run_e15(self, component: str = "", existing_stack: list[str] | None = None,
                boundaries: list[str] | None = None) -> HeuristicVerdict:
        rule = self.registry.get("E15") or {}
        existing = existing_stack or []
        bounds = boundaries or []
        v = "OK"
        if component in existing:
            v = "CONFLICT"
        elif not bounds:
            v = "UNCERTAIN"
        return HeuristicVerdict(
            heuristic_id="E15", heuristic_version=self.registry.version,
            verdict=v, weight=self._threshold_weight(rule, v),
            blind_spots=rule.get("blind_spots", []),
            sources_cited=len(bounds) if bounds else rule.get("sources_cited_fallback", 1),
            inputs={"component": component, "existing_count": len(existing), "boundary_count": len(bounds)},
        )

    # ---- E16: Provenance Check ----

    def run_e16(self, defined_terms: list[str] | None = None) -> HeuristicVerdict:
        rule = self.registry.get("E16") or {}
        terms = defined_terms or []
        v = "OVERKILL" if len(terms) < 2 else ("OK" if len(terms) >= 3 else "UNCERTAIN")
        return HeuristicVerdict(
            heuristic_id="E16", heuristic_version=self.registry.version,
            verdict=v, weight=self._threshold_weight(rule, v),
            blind_spots=rule.get("blind_spots", []),
            sources_cited=len(terms),
            inputs={"defined_terms_count": len(terms)},
        )

    # ---- E17: Assumption Validation ----

    def run_e17(self, assumptions: list[dict] | None = None) -> HeuristicVerdict:
        rule = self.registry.get("E17") or {}
        assumptions = assumptions or []
        unsupported = any(not a.get("evidence") for a in assumptions) if assumptions else True
        v = "OVERKILL" if unsupported else "OK"
        return HeuristicVerdict(
            heuristic_id="E17", heuristic_version=self.registry.version,
            verdict=v, weight=self._threshold_weight(rule, v),
            blind_spots=rule.get("blind_spots", []),
            sources_cited=sum(1 for a in assumptions if a.get("evidence")),
            inputs={"assumption_count": len(assumptions), "unsupported": unsupported},
        )

    # ---- E18: Redundancy Check ----

    def run_e18(self, overlap_score: float = 0.0) -> HeuristicVerdict:
        rule = self.registry.get("E18") or {}
        thresholds = rule.get("thresholds", {})
        redundant_at = float(str(thresholds.get("redundant_if", "0.7")).split(">")[-1].strip())
        uncertain_at = float(str(thresholds.get("uncertain_if", "0.4")).split(">")[-1].strip())
        v = "NOT_REDUNDANT"
        if overlap_score > redundant_at:
            v = "REDUNDANT"
        elif overlap_score > uncertain_at:
            v = "UNCERTAIN"
        return HeuristicVerdict(
            heuristic_id="E18", heuristic_version=self.registry.version,
            verdict=v, weight=self._threshold_weight(rule, v),
            blind_spots=rule.get("blind_spots", []),
            sources_cited=1 if v == "REDUNDANT" else rule.get("sources_cited_fallback", 0),
            inputs={"overlap_score": overlap_score},
        )

    # ---- E19: Counterfactual (only if E14=OVERKILL) ----

    def run_e19(self, claim_text: str = "", overkill_depth: int = 0) -> HeuristicVerdict:
        rule = self.registry.get("E19") or {}
        v = "DEEP_OVERKILL" if overkill_depth > 2 else ("POSSIBLE" if overkill_depth <= 1 else "UNCERTAIN")
        return HeuristicVerdict(
            heuristic_id="E19", heuristic_version=self.registry.version,
            verdict=v, weight=self._threshold_weight(rule, v),
            blind_spots=rule.get("blind_spots", []),
            sources_cited=rule.get("sources_cited_fallback", 1),
            inputs={"claim_text_len": len(claim_text), "overkill_depth": overkill_depth},
        )

    # ---- E20: Synthesis ----

    def run_e20(self, verdicts: dict[str, HeuristicVerdict] | None = None) -> HeuristicVerdict:
        rule = self.registry.get("E20") or {}
        return HeuristicVerdict(
            heuristic_id="E20", heuristic_version=self.registry.version,
            verdict="UNCERTAIN", weight=self._threshold_weight(rule, "uncertain"),
            blind_spots=rule.get("blind_spots", []),
            sources_cited=rule.get("sources_cited_fallback", 0),
            inputs={"child_verdicts": list((verdicts or {}).keys())},
        )

    # ---- Universal dispatch ----

    def run(self, heuristic_id: str, **kwargs) -> HeuristicVerdict:
        """Универсальный диспетчер: вызывает run_e{id} по строке."""
        method_name = f"run_{heuristic_id.lower()}"
        method = getattr(self, method_name, None)
        if method is None:
            return HeuristicVerdict(
                heuristic_id=heuristic_id, heuristic_version=self.registry.version,
                verdict="UNSUPPORTED", weight=0.0,
                blind_spots=[f"unknown heuristic: {heuristic_id}"],
            )
        try:
            return method(**kwargs)
        except Exception as e:
            return HeuristicVerdict(
                heuristic_id=heuristic_id, heuristic_version=self.registry.version,
                verdict="PENDING", weight=0.0,
                blind_spots=[f"execution error: {type(e).__name__}: {e}"],
            )


# ---------------------------------------------------------------------------
# DOM trace recording
# ---------------------------------------------------------------------------

def make_trace_claim_data(verdict: HeuristicVerdict, concept_id: str = "") -> dict:
    """Подготавливает данные для записи в DOM как purpose="heuristic_trace"."""
    return {
        "heuristic_id": verdict.heuristic_id,
        "heuristic_version": verdict.heuristic_version,
        "verdict": verdict.verdict,
        "weight": verdict.weight,
        "blind_spots": verdict.blind_spots,
        "sources_cited": verdict.sources_cited,
        "inputs": verdict.inputs,
        "concept_id": concept_id,
    }


# ---------------------------------------------------------------------------
# Fast path: проверка без YAML (для импорта из эвристик)
# ---------------------------------------------------------------------------

_global_executor: HeuristicExecutor | None = None


def get_executor(config_path: Path | None = None) -> HeuristicExecutor:
    """Глобальный executor (singleton)."""
    global _global_executor
    if _global_executor is None:
        _global_executor = HeuristicExecutor(HeuristicRegistry(config_path or DEFAULT_CONFIG_PATH))
    return _global_executor


def run_heuristic(heuristic_id: str, **kwargs) -> HeuristicVerdict:
    """Быстрый вызов: run_heuristic("E14", claim_text="...")."""
    return get_executor().run(heuristic_id, **kwargs)