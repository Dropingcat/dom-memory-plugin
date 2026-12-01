#!/usr/bin/env python3
"""scripts/proactive_analyzer.py — Proactive Analyzer CI (v0.4.0 component 5).

4 phases: Pattern → Gap → Compose → Prioritize.
Reads DOM claims + metrics, outputs prioritized action list.

Phase 1 (Pattern): detect recurring structures in claims (keyword clusters).
Phase 2 (Gap): find capabilities mentioned but not covered by indexed skills.
Phase 3 (Compose): combine pattern+gap into candidate actions.
Phase 4 (Prioritize): rank by risk * frequency, emit top-N.
"""
from __future__ import annotations
import json, sys, re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class ActionItem:
    action: str
    reason: str
    priority: int  # 1 (highest) .. N
    source: str    # "pattern" | "gap" | "compose"


def phase1_pattern(claims: list[dict]) -> dict[str, int]:
    """Cluster claims by keyword frequency."""
    counter: Counter = Counter()
    for c in claims:
        text = (c.get("claim_text", "") or "") + " " + (c.get("name", "") or "")
        words = re.findall(r"[a-zA-Zа-яА-ЯёЁ_]{4,}", text.lower())
        counter.update(w for w in words if w not in {"that", "this", "with", "from", "should", "implement", "using"})
    return dict(counter.most_common(20))


def phase2_gap(claims: list[dict], catalog: list[str] | None = None) -> list[str]:
    """Find terms mentioned in claims but not covered by catalog."""
    catalog = catalog or []
    cat_set = set(c.lower() for c in catalog)
    gaps = []
    for c in claims:
        text = (c.get("claim_text", "") or "")
        terms = re.findall(r"[a-zA-Zа-яА-ЯёЁ_]{4,}", text.lower())
        for t in terms:
            if t not in cat_set and t not in gaps and len(t) > 5:
                gaps.append(t)
    return gaps[:10]


def phase3_compose(patterns: dict[str, int], gaps: list[str]) -> list[ActionItem]:
    """Combine: high-frequency uncovered term → compose action."""
    items = []
    for term, freq in sorted(patterns.items(), key=lambda x: -x[1]):
        if term in gaps:
            items.append(ActionItem(
                action=f"add skill or claim for '{term}'",
                reason=f"mentioned {freq}x, not in catalog",
                priority=0,  # set in phase4
                source="compose",
            ))
    return items


def phase4_prioritize(items: list[ActionItem], top_n: int = 5) -> list[ActionItem]:
    """Sort by frequency proxy (priority field set from compose)."""
    ranked = sorted(items, key=lambda x: -x.priority if x.priority else 0)
    for i, item in enumerate(ranked[:top_n], 1):
        item.priority = i
    return ranked[:top_n]


def analyze(claims: list[dict], catalog: list[str] | None = None, top_n: int = 5) -> list[ActionItem]:
    patterns = phase1_pattern(claims)
    gaps = phase2_gap(claims, catalog)
    composed = phase3_compose(patterns, gaps)
    return phase4_prioritize(composed, top_n)


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="Proactive Analyzer CI (4 phases)")
    p.add_argument("--claims-json", type=Path, default=None)
    p.add_argument("--catalog", nargs="*", default=None)
    p.add_argument("--top-n", type=int, default=5)
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)

    claims = []
    if args.claims_json and args.claims_json.exists():
        claims = json.loads(args.claims_json.read_text(encoding="utf-8"))

    items = analyze(claims, args.catalog, args.top_n)

    if args.json:
        print(json.dumps({"actions": [
            {"priority": i.priority, "action": i.action, "reason": i.reason, "source": i.source}
            for i in items]}, ensure_ascii=False, indent=2))
    else:
        print(f"Proactive Analyzer: {len(items)} actions")
        for i in items:
            print(f"  {i.priority}. [{i.source}] {i.action}")
            print(f"     {i.reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())