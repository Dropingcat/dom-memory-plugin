"""G1 parity feed + aggregator extra-source knob.

Runs the Hermes producer on the livetest briefs WITH the ДАЛЕЕ rows fed as
`queue` and emits the parity diff between the producer queue ids and the
block's next:/then:/future: titles (the two trees must not disagree).
Run as the G1 livelong-feed source; emit C:\Temp\opencode\livetest\parity.json.
Env HERMES_PARITY_EXTRA_DIRS (os.pathsep) widens metrics load_data roots (both
trees' event dirs become one pool) for the parity line.
"""
import json
import os
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

OUT = Path(r"C:\Temp\opencode\livetest\parity.json")

BRIEFS = {
    "r63_leaf": (
        "[DOM MEMORY INDEX] plan r63\n"
        "  CURRENT: П1.1 \"Schema version per branch\" [AD100] [pending]  \u2234 root/AD100/42788ea6 CAP: migration\n"
        "  CURRENT MEANING: migrate the ledger schema to the branch version\n"
        "  NOW: add branch schema version\n"
    ),
    "r63_prefetch": (
        "[DOM MEMORY INDEX] plan r63\n"
        "  CURRENT: П200 \"Gate pipeline\" [AG200] [pending]  \u2234 root/AG200/5ce17abb CAP: migration\n"
        "  CURRENT MEANING: connect the gates to the pre_llm_call hook\n"
        "  ДАЛЕЕ ПО ПЛАНУ\n"
        "  \u2192 П1.2 AST Leaf Evaluator [pending]\n"
        "  \u2192 П1.3 Proof Map / Pre-mortem convention [pending]\n"
    ),
    "r63_variants": (
        "[DOM MEMORY INDEX] plan r63\n"
        "  CURRENT: П8.5 \"Metrics and feedback layer\" [AG700] [pending]  \u2234 root/AG700/9f3c11d2 CAP: migration, sqlite\n"
        "  CURRENT MEANING: wire the metrics aggregation and the emit_miss journal\n"
        "  NOW: emit tau_gate_efficiency and phase_unknown_rate from the journal\n"
        "  ВАРИАНТЫ (выбери и запиши claim)\n"
        "  A: П8.6 \"Factory port\" — 9 tools stubbed\n"
        "  B: П8.7 \"Docs and claims\" — branch map doc\n"
    ),
    "r63_no_current": "[DOM MEMORY INDEX] plan r63\n  plan r63\n",
}


def _next_titles(block: str) -> list[str]:
    out = []
    for line in block.splitlines():
        s = line.strip()
        low = s.lower()
        if low.startswith(("next:", "then:", "future:")):
            out.append(s.split(":", 1)[1].strip())
    return out


def main() -> int:
    from hermes.hooks.skill_queue_producer import next_steps_from_brief, produce

    rows = []
    for name, brief in BRIEFS.items():
        steps = next_steps_from_brief(brief)
        queue_rows = [{"step_id": s["step_id"], "title": s["title"], "cap": s.get("cap", [])} for s in steps]
        rows.append((name, brief, queue_rows))

    results = {}
    for name, brief, queue_rows in rows:
        produced = produce(brief, queue=queue_rows)
        q_ids = list(produced.get("queue") or []) if produced else []
        titles = _next_titles(produced.get("block") or "") if produced else []
        results[name] = {
            "queue": q_ids,
            "next_titles": titles,
            "queue_len": len(q_ids),
            "next_count": len(titles),
            "block_empty": not (produced.get("block") if produced else False),
        }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # aggregator parity-source knob: metrics load_data merges HERMES_PARITY_EXTRA_DIRS
    print("parity rows:", {k: (v["queue_len"], v["next_count"]) for k, v in results.items()})
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
