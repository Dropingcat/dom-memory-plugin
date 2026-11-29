#!/usr/bin/env python3
"""scripts/linkage_analyzer.py — анализ связности графа сущностей.

Многоступенчатая эвристика (CHECK-EIGHT -> почему-посему -> GOOD/BAD -> 3-уровн. валидация).
Выявляет и замыкает разрывы в графе.
"""
from __future__ import annotations
import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class Gap:
    gap_id: str
    description: str
    severity: str  # MINOR, MAJOR, CRITICAL
    affected_entities: List[str]
    proposed_fix: str
    tier: str = "T2"


@dataclass
class LinkageMetrics:
    claims_total: int = 0
    claims_with_basis: int = 0
    basis_completeness: float = 0.0
    max_chain_depth: int = 0
    isolated_claims: List[str] = field(default_factory=list)
    plan_coverage: float = 0.0
    dependency_coverage: float = 0.0


@dataclass
class LinkageReport:
    metrics: LinkageMetrics
    gaps: List[Gap]
    recommendations: List[str]


class LinkageAnalyzer:
    def __init__(self, graph: Dict):
        self.graph = graph
        self.metrics = LinkageMetrics()
        self.gaps: List[Gap] = []

    def analyze(self) -> LinkageReport:
        self._compute_metrics()
        self._detect_missing_basis()
        self._detect_isolated()
        self._detect_dependencies()
        recs = self._recommendations()
        return LinkageReport(metrics=self.metrics, gaps=self.gaps, recommendations=recs)

    def _compute_metrics(self):
        claims = [k for k in self.graph if k.startswith(("0","1","2","3","4","5","6","7","8","9","a","b","c","d","e","f")) and len(k) > 8]
        self.metrics.claims_total = len(claims)
        self.metrics.claims_with_basis = sum(1 for c in claims if self.graph[c].get("basis"))
        self.metrics.basis_completeness = self.metrics.claims_with_basis / max(1, self.metrics.claims_total)

        def depth(cid, seen):
            if cid in seen: return 0
            seen.add(cid)
            bases = self.graph.get(cid, {}).get("basis", [])
            if not bases: return 1
            return 1 + max(depth(b, seen) for b in bases)
        self.metrics.max_chain_depth = max((depth(c, set()) for c in claims), default=0)

        self.metrics.isolated_claims = [c for c in claims if not self.graph.get(c, {}).get("basis") and not self.graph.get(c, {}).get("links_to")]

    def _detect_missing_basis(self):
        claims = [k for k in self.graph if k.startswith(("0","1","2","3","4","5","6","7","8","9")) and len(k) > 8]
        for c in claims:
            if not self.graph[c].get("basis"):
                self.gaps.append(Gap(gap_id=f"{c[:8]}_no_basis", severity="MAJOR",
                    description=f"Claim {c[:8]} без basis", affected_entities=[c],
                    proposed_fix="dom_update с basis"))

    def _detect_isolated(self):
        for c in self.metrics.isolated_claims:
            self.gaps.append(Gap(gap_id=f"{c[:8]}_isolated", severity="CRITICAL",
                description=f"Claim {c[:8]} изолирован", affected_entities=[c],
                proposed_fix="Связать с plan item или claim через dom_annotate"))

    def _detect_dependencies(self):
        items = [k for k in self.graph if k.startswith("П")]
        has_dep = sum(1 for i in items if self.graph[i].get("depends_on"))
        if has_dep < len(items):
            self.gaps.append(Gap(gap_id="deps_not_documented", severity="MAJOR",
                description=f"Зависимости не зафиксированы: {has_dep}/{len(items)}",
                affected_entities=items, proposed_fix="Создать claims с purpose='dependency'"))

    def _recommendations(self) -> List[str]:
        recs = []
        crit = [g for g in self.gaps if g.severity == "CRITICAL"]
        major = [g for g in self.gaps if g.severity == "MAJOR"]
        if crit: recs.append(f"CRITICAL: исправить {len(crit)} изолированных claims")
        if major: recs.append(f"MAJOR: добавить basis к {len([g for g in major if 'basis' in g.gap_id])} claims")
        return recs


# ============================================================================
# EXAMPLE
# ============================================================================
if __name__ == "__main__":
    GRAPH = {
        "14ec8e5e": {"links_to": ["П1"], "basis": []},
        "99112ed1": {"links_to": ["П1"], "basis": []},
        "303b340b": {"links_to": ["П1.5"], "basis": ["5435d491", "63f8f341"]},
        "П1": {"header": "905a0484", "supporting": ["14ec8e5e", "99112ed1"]},
        "П1.2": {"header": "c97a9771"},
        "П1.5": {"header": "c7fec565"},
    }
    a = LinkageAnalyzer(GRAPH)
    r = a.analyze()
    print(f"basis_completeness: {r.metrics.basis_completeness:.0%}")
    print(f"isolated: {len(r.metrics.isolated_claims)}")
    print(f"gaps: {len(r.gaps)}")
    for g in r.gaps:
        print(f"  [{g.severity}] {g.gap_id}")
    for rec in r.recommendations:
        print(f"  -> {rec}")