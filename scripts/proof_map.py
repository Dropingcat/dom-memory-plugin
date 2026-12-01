#!/usr/bin/env python3
"""scripts/proof_map.py — Proof Map: pre-mortem для risk≥MEDIUM.

spec_variant + E-Anchor verdict → ProofNode(graph) → pre_mortem() → report.
"""
from __future__ import annotations
import json, sys, time, hashlib
from dataclasses import dataclass, field
from typing import Optional

RISK = {"LOW", "MEDIUM", "HIGH"}
RISK_WEIGHT = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}


@dataclass
class ProofNode:
    id: str
    text: str
    parent_id: Optional[str] = None
    risk: str = "MEDIUM"
    evidence: list[str] = field(default_factory=list)
    pre_mortem: list[str] = field(default_factory=list)
    children: list[str] = field(default_factory=list)


@dataclass
class ProofMap:
    assertion: str
    nodes: list[ProofNode] = field(default_factory=list)
    verdict: str = "PENDING"

    def add_node(self, text: str, risk: str = "MEDIUM", parent_id: Optional[str] = None) -> ProofNode:
        nid = f"PM_{hashlib.md5(text.encode()).hexdigest()[:8]}"
        node = ProofNode(id=nid, text=text, risk=risk, parent_id=parent_id)
        self.nodes.append(node)
        return node


def pre_mortem(node: ProofNode) -> list[str]:
    """Generate pre-mortem: 3 reasons this node fails.
    Deterministic rule-based (no LLM)."""
    reasons = []
    if node.risk == "HIGH":
        reasons.append(f"[HIGH] {node.text[:40]}: execution dependeru on external system — no fallback")
        reasons.append(f"[HIGH] {node.text[:40]}: timing constraint — may exceed budget")
    if node.risk in ("MEDIUM", "HIGH"):
        reasons.append(f"[MEDIUM] {node.text[:40]}: requires integration — interface not yet defined")
    if not node.evidence:
        reasons.append(f"[LOW] No evidence cited — risk of misestimating scope")
    return reasons[:3]


def build(assertion: str, verdict: str = "PENDING", risk: str = "MEDIUM") -> ProofMap:
    pm = ProofMap(assertion=assertion, verdict=verdict)
    root = pm.add_node(assertion, risk=risk)
    root.pre_mortem = pre_mortem(root)
    if risk in ("MEDIUM", "HIGH"):
        sub1 = pm.add_node(f"Subgoal: implement {assertion[:30]}...", risk=risk, parent_id=root.id)
        sub1.pre_mortem = pre_mortem(sub1)
        root.children.append(sub1.id)
        sub2 = pm.add_node(f"Subgoal: verify {assertion[:30]}...", risk=max(RISK, key=lambda r: RISK_WEIGHT[r]) if risk == "HIGH" else "MEDIUM", parent_id=root.id)
        sub2.pre_mortem = pre_mortem(sub2)
        root.children.append(sub2.id)
    return pm


def report(pm: ProofMap) -> dict:
    risks = sorted(set(n.risk for n in pm.nodes))
    return {
        "assertion": pm.assertion,
        "verdict": pm.verdict,
        "nodes": len(pm.nodes),
        "risks": list(risks),
        "max_risk": max(risks, key=lambda r: RISK_WEIGHT[r]) if risks else "LOW",
        "total_pre_mortem_entries": sum(len(n.pre_mortem) for n in pm.nodes),
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="Proof Map pre-mortem")
    p.add_argument("assertion", help="spec_variant assertion")
    p.add_argument("--risk", choices=["LOW", "MEDIUM", "HIGH"], default="MEDIUM")
    p.add_argument("--verdict", default="PENDING")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    pm = build(args.assertion, args.verdict, args.risk)
    r = report(pm)
    if args.json:
        print(json.dumps({"proof_map": {
            "assertion": pm.assertion, "verdict": pm.verdict, "nodes": [
                {"id": n.id, "text": n.text[:60], "risk": n.risk, "pre_mortem": n.pre_mortem}
                for n in pm.nodes
            ],
        }, "summary": r}, ensure_ascii=False, indent=2))
    else:
        print(f"Proof Map: {pm.assertion[:50]}")
        print(f"Verdict: {pm.verdict}  Risk: {r['max_risk']}  Nodes: {r['nodes']}")
        for n in pm.nodes:
            sign = " " if n.risk == "LOW" else ("!" if n.risk == "MEDIUM" else "!!")
            print(f"  [{sign}] {n.text[:55]} ({n.risk})")
            for pm_entry in n.pre_mortem:
                print(f"    -> {pm_entry}")
    return 0 if r["max_risk"] == "LOW" else 1


if __name__ == "__main__":
    sys.exit(main())