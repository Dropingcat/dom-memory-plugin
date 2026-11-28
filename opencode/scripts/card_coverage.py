"""Validate card coverage and produce coverage report.

Usage:
    python card_coverage.py                          # check all CAPs in use
    python card_coverage.py --cap sqlite,testing     # check specific CAP
    python card_coverage.py --flashback              # print flashback for debug
    
Returns:
    JSON with coverage, gaps, advisory, flashback
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

PLUGIN_ROOT = Path(__file__).resolve().parents[1] if __file__ else Path.cwd()
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))


def load_cards(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Load skills.card.json and return cards list."""
    p = path or PLUGIN_ROOT / "opencode" / "mockup" / "skills.card.json"
    with open(p, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("cards", [])


def coverage_report(cap_list: List[str], cards: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Check which cards cover each CAP."""
    report = {}
    for cap in cap_list:
        matching = [c for c in cards if cap in c.get("provides", [])]
        report[cap] = {
            "count": len(matching),
            "cards": [c["id"] for c in matching],
            "covered": len(matching) >= 1,
        }
    return report


def flashback(step: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
    """Generate flashback: why queue is empty, where it failed."""
    reasons = []
    if not result.get("queue"):
        reasons.append("QUEUE_EMPTY: no consensus queue for this step")
    if result.get("missing_caps"):
        reasons.append(f"MISSING_CAPS: {result['missing_caps']} not covered by any card in queue")
    if result.get("advisory"):
        reasons.append(f"ADVISORY_ONLY: cards {result['advisory']} matched but not in consensus")
    if not result.get("groups"):
        reasons.append("NO_GROUPS: step didn't match any skill group")
    return {
        "step_id": step.get("step_id"),
        "cap": step.get("cap", []),
        "queue": result.get("queue", []),
        "advisory": result.get("advisory", []),
        "gaps": result.get("gaps", []),
        "reasons": reasons,
        "block_text": result.get("block_text", ""),
    }


def render_block(result: Dict[str, Any], flash: Optional[Dict[str, Any]] = None) -> List[str]:
    """Render the card block for brief/monitor display."""
    lines = []
    queue = result.get("queue", [])
    advisory = result.get("advisory", [])
    gaps = result.get("gaps", [])
    
    if queue:
        lines.append("  КАРТОЧКИ (очередь):")
        for q in queue[:4]:
            lines.append(f"    ✓ {q}")
    if advisory:
        lines.append("  КАРТОЧКИ (advisory):")
        for a in advisory[:6]:
            lines.append(f"    → {a}")
    if gaps:
        lines.append("  ПРОБЕЛЫ:")
        for g in gaps[:3]:
            lines.append(f"    ⚠ {g}")
    if flash and flash.get("reasons"):
        lines.append("  ФЛЕШБЕК:")
        for r in flash["reasons"][:3]:
            lines.append(f"    {r}")
    return lines


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--cap", help="Comma-separated CAP list")
    parser.add_argument("--flashback", action="store_true", help="Debug mode")
    args = parser.parse_args()
    
    cards = load_cards()
    cap_list = args.cap.split(",") if args.cap else ["sqlite", "migration", "testing"]
    
    report = coverage_report(cap_list, cards)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    
    if args.flashback:
        from mockup.skill_select import select_step
        step = {"step_id": "П1", "title": "test", "cap": cap_list}
        result = select_step(step)
        fb = flashback(step, result)
        print("\n=== FLASHBACK ===")
        print(json.dumps(fb, indent=2, ensure_ascii=False))
        block = render_block(result, fb)
        print("\n=== CARD BLOCK ===")
        print("\n".join(block))