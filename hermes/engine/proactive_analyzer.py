"""Proactive analyzer: 4-phase analysis of DOM state -> proposals.

Phase 1: Pattern Recognition - find repeated patterns in claims
Phase 2: Gap Analysis - compare patterns to development vector
Phase 3: Speculative Composition - compose new solutions from existing blocks
Phase 4: Prioritization - rank proposals by impact/effort/alignment

Deterministic only: patterns are substring triggers, scoring is a fixed
weighted sum. No model calls, no clock, no filesystem.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum


class RiskLevel(Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass(frozen=True)
class ProactiveProposal:
    """One composed proposal; ``based_on`` names the blocks it reuses."""

    proposal_id: str
    title: str
    description: str
    rationale: str
    vector_alignment: float       # 0..1
    estimated_effort: str
    risk_level: RiskLevel
    based_on: tuple[str, ...] = ()
    target_plan_item: str = ''


class ProactiveAnalyzer:
    """4-phase proactive analysis over a claim stream."""

    def __init__(self, vector: str = "Improve DOM plugin quality and reduce prompt overhead"):
        self.vector = vector

    # ---------------------------------------------------------------- phase 1
    def pattern_recognition(self, claims: list[dict]) -> list[dict]:
        """Phase 1: Extract patterns from claim texts (most frequent first)."""
        patterns: Counter[str] = Counter()
        examples: dict[str, str] = {}
        for c in claims:
            text = str(c.get('text', '') or '') + ' ' + str(c.get('preview', '') or '')
            for pid, pdef in COMMON_PATTERNS.items():
                if all(trigger in text for trigger in pdef['triggers']):
                    patterns[pid] += 1
                    if pid not in examples:
                        examples[pid] = str(c.get('claim_id', '') or '')[:12]
        return [{'id': pid, 'count': cnt, 'example': examples.get(pid, '')}
                for pid, cnt in patterns.most_common()]

    # ---------------------------------------------------------------- phase 2
    def gap_analysis(self, patterns: list[dict]) -> list[str]:
        """Phase 2: What's missing given the vector and the observed patterns.

        Each gap is ``<gap_id>: <evidence>`` so :meth:`compose` can route it.
        """
        counts = {str(p.get('id', '')): int(p.get('count', 0) or 0) for p in patterns}
        gaps: list[str] = []

        used = counts.get('annotate_property', 0)
        if used >= 3:
            gaps.append(f"automate_metric_tracking: dom_annotate+property used {used} times "
                        f"\u2014 create metric_tracker tool")

        gate_hits = counts.get('gate_errors', 0)
        if gate_hits >= 2:
            gaps.append(f"gate_feedback_loop: GATE_NO_READ appears {gate_hits} times "
                        f"\u2014 add pre-check before write")

        chained = counts.get('find_then_context', 0)
        if chained >= 3:
            gaps.append(f"dom_search_related: dom_find\u2192dom_context chain {chained} times "
                        f"\u2014 merge into dom_search_related tool")

        caps = counts.get('repeated_cap', 0)
        if caps:
            gaps.append(f"cap_cache: cap=[{caps}] repeating \u2014 add cap cache")

        return gaps

    # ---------------------------------------------------------------- phase 3
    def compose(self, gaps: list[str], existing: list[str]) -> list[ProactiveProposal]:
        """Phase 3: Compose proposals from gaps, reusing ``existing`` blocks."""
        reused = tuple(str(name) for name in existing)
        proposals: list[ProactiveProposal] = []
        n = 1

        for gap in gaps:
            gap_id = gap.split(':', 1)[0].strip()

            if gap_id == 'automate_metric_tracking':
                proposals.append(ProactiveProposal(
                    proposal_id=f"PROP-{n:03d}", title="Automate metric tracking",
                    description="Create metric_tracker.py: auto-extracts metrics from "
                                "dom_annotate+property calls using existing dom_find pattern",
                    rationale="Pattern used 3+ times indicates need for tooling",
                    vector_alignment=0.85, estimated_effort="2 days", risk_level=RiskLevel.LOW,
                    based_on=('dom_annotate', 'dom_find') + (reused or ('claims',))))
                n += 1

            elif gap_id == 'gate_feedback_loop':
                proposals.append(ProactiveProposal(
                    proposal_id=f"PROP-{n:03d}", title="Gate feedback loop",
                    description="Add pre-check before write: before dom_claim/update/annotate, "
                                "check read_receipt and warn early",
                    rationale="GATE_NO_READ recurring \u2014 proactive check reduces errors",
                    vector_alignment=0.9, estimated_effort="1 day", risk_level=RiskLevel.LOW,
                    based_on=('read_receipts', 'admission.py')))
                n += 1

            elif gap_id == 'dom_search_related':
                proposals.append(ProactiveProposal(
                    proposal_id=f"PROP-{n:03d}", title="dom_search_related tool",
                    description="New MCP tool combining dom_find + dom_context: search for claims "
                                "semantically related to a given claim_id or topic",
                    rationale="dom_find\u2192dom_context chain executed repeatedly "
                              "\u2014 merge into single tool with context awareness",
                    vector_alignment=0.8, estimated_effort="3 days", risk_level=RiskLevel.MEDIUM,
                    based_on=('dom_find', 'dom_context')))
                n += 1

            elif gap_id == 'cap_cache':
                proposals.append(ProactiveProposal(
                    proposal_id=f"PROP-{n:03d}", title="Cap cache for queue producer",
                    description="Cache producer result by cap hash \u2014 avoid re-running "
                                "BM25+consensus for identical caps across steps",
                    rationale="Same capabilities requested multiple times; caching saves "
                              "~0.25s per duplicate call",
                    vector_alignment=0.75, estimated_effort="4 hours", risk_level=RiskLevel.LOW,
                    based_on=('queue_producer.py', 'skill_text.py')))
                n += 1

        return proposals

    # ---------------------------------------------------------------- phase 4
    def prioritize(self, proposals: list[ProactiveProposal]) -> list[ProactiveProposal]:
        """Phase 4: Sort by composite score (alignment .4, effort .3, risk .3)."""
        effort_map = {'4 hours': 0.9, '1 day': 0.7, '2 days': 0.5, '3 days': 0.3}
        risk_map = {RiskLevel.LOW: 0.9, RiskLevel.MEDIUM: 0.5, RiskLevel.HIGH: 0.2}

        def score(p: ProactiveProposal) -> float:
            return (p.vector_alignment * 0.4
                    + effort_map.get(p.estimated_effort, 0.5) * 0.3
                    + risk_map.get(p.risk_level, 0.5) * 0.3)

        return sorted(proposals, key=score, reverse=True)


COMMON_PATTERNS = {
    'annotate_property': {'name': 'dom_annotate(kind=property) for metrics',
                          'triggers': ['dom_annotate', 'property']},
    'find_then_context': {'name': 'dom_find \u2192 dom_context chain',
                          'triggers': ['dom_find', 'dom_context']},
    'gate_errors': {'name': 'GATE_NO_READ errors', 'triggers': ['GATE_NO_READ']},
    'repeated_cap': {'name': 'Same capabilities repeated',
                     'triggers': ['cap', 'sqlite', 'migration']},
}
