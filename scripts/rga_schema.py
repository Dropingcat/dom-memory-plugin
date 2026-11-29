#!/usr/bin/env python3
"""scripts/rga_schema.py — Reflexive Graph Architecture: data structures.

RGA = (N, E, M, C)
  N — узлы графа (assertion, question, answer, hypothesis, decision)
  E — рёбра (generates, refutes, reinforces, depends_on, contradicts)
  M — метрики на фоне каждого узла
  C — циклы роста графа
"""
from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Literal, Optional


# ============================================================================
# ENUMS
# ============================================================================
class NodeType(str, Enum):
    ASSERTION = "assertion"
    QUESTION = "question"
    ANSWER = "answer"
    HYPOTHESIS = "hypothesis"
    DECISION = "decision"
    METRIC = "metric"

class EdgeType(str, Enum):
    GENERATES = "generates"
    REFUTES = "refutes"
    REINFORCES = "reinforces"
    DEPENDS_ON = "depends_on"
    CONTRADICTS = "contradicts"

class Tier(str, Enum):
    T0 = "T0"
    T1 = "T1"
    T2 = "T2"
    T3 = "T3"
    T4 = "T4"

class Verdict(str, Enum):
    ADOPT = "ADOPT"
    DEFER = "DEFER"
    REJECT = "REJECT"
    SIMPLIFY = "SIMPLIFY"
    RESOLVE = "RESOLVE"


# ============================================================================
# NODE TYPES
# ============================================================================
@dataclass
class Grain:
    grain_id: str
    text: str
    source: str = "ai"
    grain_type: str = "observation"
    confidence: float = 0.0
    scope: str = ""
    plan_task_refs: list[str] = field(default_factory=list)


@dataclass
class Question:
    question_id: str
    text: str
    level: str = "E14"  # L1-L5, E14-E20, recursive
    parent_grain_id: Optional[str] = None
    parent_question_id: Optional[str] = None
    status: str = "open"  # open / closed / deferred
    depth: int = 0


@dataclass
class Answer:
    answer_id: str
    text: str
    question_id: str
    source: str = "session"  # session / dom / code / user / llm
    confidence: float = 0.0
    relevance: float = 0.0
    urgency: int = 0  # 0-3


@dataclass
class Hypothesis:
    hypothesis_id: str
    text: str
    parent_question_id: str
    status: str = "untested"  # untested / confirmed / refuted
    evidence: list[str] = field(default_factory=list)


@dataclass
class RGADecision:
    decision_id: str
    decision: Verdict
    grain_id: Optional[str] = None
    rationale: str = ""
    basis: list[str] = field(default_factory=list)
    formalized_claim_id: Optional[str] = None


# ============================================================================
# METRICS
# ============================================================================
@dataclass
class NodeMetrics:
    confidence: float = 0.0
    depth: int = 0
    tokens_spent: int = 0
    blocker_level: int = 0  # 0-3
    vector_alignment: float = 0.0
    children_count: int = 0
    cycle_count: int = 0
    contradictions: int = 0
    subtree_score: float = 0.0
    subtree_risk: float = 0.0


@dataclass
class GraphMetrics:
    total_nodes: int = 0
    total_edges: int = 0
    density: float = 0.0
    depth_max: int = 0
    leaf_ratio: float = 0.0
    convergence_rate: float = 0.0
    answer_quality: float = 0.0
    coverage: float = 0.0
    orphan_ratio: float = 0.0

    def compute(self, questions: list[Question], answers: list[Answer]) -> None:
        open_q = sum(1 for q in questions if q.status == "open")
        closed_q = sum(1 for q in questions if q.status == "closed")
        total_q = len(questions) or 1
        total_a = len(answers) or 1

        self.total_nodes = len(questions) + len(answers)
        self.leaf_ratio = open_q / total_q
        self.convergence_rate = closed_q / total_q
        self.answer_quality = sum(a.confidence for a in answers) / total_a
        self.depth_max = max((q.depth for q in questions), default=0)


# ============================================================================
# EDGE
# ============================================================================
@dataclass
class Edge:
    source_id: str
    target_id: str
    edge_type: EdgeType
    weight: float = 1.0


# ============================================================================
# GRAPH
# ============================================================================
@dataclass
class RGA:
    grains: list[Grain] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    answers: list[Answer] = field(default_factory=list)
    hypotheses: list[Hypothesis] = field(default_factory=list)
    decisions: list[RGADecision] = field(default_factory=list)
    edges: list[Edge] = field(default_factory=list)

    def metrics(self) -> GraphMetrics:
        m = GraphMetrics()
        m.compute(self.questions, self.answers)
        return m


# ============================================================================
# VALUE TIER (E21)
# ============================================================================
TIER_PROFILES = {
    "T0": {"why_depth": 4, "check_eight": True, "gates": ["w","r","t","a"], "alpha": 1.0, "budget_k": 1.0},
    "T1": {"why_depth": 3, "check_eight": True, "gates": ["w","r","t"],     "alpha": 0.8, "budget_k": 0.75},
    "T2": {"why_depth": 2, "check_eight": True, "gates": ["w","r","t"],     "alpha": 0.6, "budget_k": 0.5},
    "T3": {"why_depth": 1, "check_eight": False,"gates": ["w"],             "alpha": 0.4, "budget_k": 0.25},
    "T4": {"why_depth": 2, "check_eight": True, "gates": [],                "alpha": 0.2, "budget_k": 0.1},
}

CRITICALITY_SIGNALS = {
    "high": ["ledger", "dom.sqlite", "append-only", "ingest", "base_revision",
             "chain_broken", "root_immutable", "plan_conflict"],
    "medium": ["hook", "inject", "checkpoint", "queue", "factory"],
    "low": ["audit", "telemetry", "crosscheck", "test", "fixture"],
}


def classify_value(obj_path: str, obj_type: str = "script", call_freq: int = 0) -> tuple[Tier, float]:
    text = (obj_path + " " + obj_type).lower()
    crit = 0.0
    for signal in CRITICALITY_SIGNALS["high"]:
        if signal in text:
            crit = max(crit, 0.9)
    for signal in CRITICALITY_SIGNALS["medium"]:
        if signal in text:
            crit = max(crit, 0.6)
    for signal in CRITICALITY_SIGNALS["low"]:
        if signal in text:
            crit = max(crit, 0.3)

    freq = min(1.0, call_freq / 1000.0)
    irrev_map = {"hook": 0.8, "mcp_tool": 0.7, "script": 0.5, "test": 0.2, "doc": 0.1, "concept": 0.3}
    irrev = irrev_map.get(obj_type, 0.5)
    strat = 0.9 if ("ADR" in text or "architecture" in text) else (0.7 if "concept" in text else 0.5)

    total = 0.4 * crit + 0.2 * freq + 0.3 * irrev + 0.1 * strat
    if total >= 0.8:
        tier = Tier.T0
    elif total >= 0.6:
        tier = Tier.T1
    elif total >= 0.4:
        tier = Tier.T2
    elif total >= 0.2:
        tier = Tier.T3
    else:
        tier = Tier.T4
    return tier, round(total, 2)


def get_profile(tier: Tier) -> dict:
    return TIER_PROFILES[tier.value]


# ============================================================================
# QUICK TEST
# ============================================================================
if __name__ == "__main__":
    examples = [
        ("opencode/hooks/plan_hook.py", "hook", 5000),
        ("scripts/crosscheck_pylint.py", "script", 10),
        ("docs/DORC_ADR.md", "concept", 0),
    ]
    for path, typ, freq in examples:
        tier, score = classify_value(path, typ, freq)
        prof = get_profile(tier)
        print(f"{path}: {tier.value} V={score} depth={prof['why_depth']} gates={prof['gates']}")