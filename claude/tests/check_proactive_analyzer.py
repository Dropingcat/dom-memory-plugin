"""Test proactive analyzer 4 phases.

    python -B tests/check_proactive_analyzer.py
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / 'opencode'
if not (PKG / 'mockup' / 'proactive_analyzer.py').is_file():   # mirrored copy under claude/tests
    PKG = ROOT.parent / 'opencode'
sys.path.insert(0, str(PKG))

from mockup.proactive_analyzer import ProactiveAnalyzer, ProactiveProposal, RiskLevel


def main() -> int:
    a = ProactiveAnalyzer()
    claims = [
        {'claim_id': 'c1', 'text': 'dom_annotate + property for metrics', 'preview': 'metric tracking'},
        {'claim_id': 'c2', 'text': 'dom_find + dom_context together', 'preview': 'search'},
        {'claim_id': 'c3', 'text': 'GATE_NO_READ on claim write', 'preview': 'error gate'},
        {'claim_id': 'c4', 'text': 'dom_annotate + property again', 'preview': 'second metric'},
        {'claim_id': 'c5', 'text': 'dom_find + dom_context chain', 'preview': 'related search'},
        {'claim_id': 'c6', 'text': 'GATE_NO_READ again', 'preview': 'second error'},
        {'claim_id': 'c7', 'text': 'dom_annotate + property third', 'preview': 'third metric'},
        {'claim_id': 'c8', 'text': 'cap sqlite migration', 'preview': 'cap test'},
        {'claim_id': 'c9', 'text': 'cap sqlite migration again', 'preview': 'cap repeat'},
    ]

    # Phase 1
    patterns = a.pattern_recognition(claims)
    assert len(patterns) >= 2, f"Expected \u22652 patterns, got {len(patterns)}: {patterns}"
    print(f"Phase 1 PASS: {len(patterns)} patterns found")

    # Phase 2
    gaps = a.gap_analysis(patterns)
    assert len(gaps) >= 2, f"Expected \u22652 gaps, got {len(gaps)}: {gaps}"
    print(f"Phase 2 PASS: {len(gaps)} gaps: {[g.split(':')[0] for g in gaps]}")

    # Phase 3
    proposals = a.compose(gaps, ['dom_annotate', 'dom_find'])
    assert len(proposals) >= 2, f"Expected \u22652 proposals, got {len(proposals)}"
    assert all(isinstance(p, ProactiveProposal) for p in proposals)
    assert len({p.proposal_id for p in proposals}) == len(proposals), "proposal ids must be unique"
    print(f"Phase 3 PASS: {len(proposals)} proposals")

    # Phase 4
    ranked = a.prioritize(proposals)
    assert len(ranked) == len(proposals)
    assert ranked[0].vector_alignment >= ranked[-1].vector_alignment or ranked[0].risk_level.value <= ranked[-1].risk_level.value
    print(f"Phase 4 PASS: top={ranked[0].title} ({ranked[0].estimated_effort})")

    print(f"\nPASS proactive_analyzer: {len(patterns)} patterns, {len(gaps)} gaps, {len(proposals)} proposals")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
