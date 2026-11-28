#!/usr/bin/env python3
"""CHECK-EIGHT: component evaluation framework for merge decisions.

Usage:
  python tools/evaluate_component.py --name score --component skill_router.py --author AP200
  python tools/evaluate_component.py --name select_pipeline --component skill_select.py --author AQ200

Output: JSON with F(element) = (good, bad, blocker, vector_align)
"""
import argparse, json, sys, os
from pathlib import Path
from typing import Optional

REPO = Path(__file__).resolve().parents[1]

QUESTIONS = {
    1: ("WHAT", "Что сделано? (файл:строка, сигнатура, вход/выход)"),
    2: ("WHY_GOOD", "Почему хорошо? (точность, скорость, простота, детерминизм)"),
    3: ("WHY_BAD", "Почему плохо? (зависимости, ограничения, неучтённые кейсы)"),
    4: ("BLOCKER", "Блокер? (NONE/MINOR/MAJOR/CRITICAL — мешает слиянию?)"),
    5: ("HELPS", "Помогает главной задаче? (ДА/НЕТ — ускоряет/замедляет?)"),
    6: ("STRENGTHEN", "Усилить? (что добавить/улучшить для полной функциональности)"),
    7: ("CHANGE", "Изменить? (можно ли изменить API без потери совместимости)"),
    8: ("NEW_ENTITIES", "Новые сущности? (сколько модулей/файлов нужно создать)"),
}

BLOCKER_WEIGHTS = {"CRITICAL": 5, "MAJOR": 4, "MINOR": 2, "NONE": 0}

def evaluate(name: str, component: str, author: str, answers: dict[str, str]) -> dict:
    """Run CHECK-EIGHT and produce F(element)."""
    # 1. Calculate good_score from answers
    good_signals = 0
    total_signals = 0
    for qnum, (key, _) in QUESTIONS.items():
        ans = answers.get(key, "")
        if "БЛОКЕР? НЕТ" in ans.upper() or "BLOCKER? NO" in ans.upper():
            blocker = "NONE"
        elif "CRITICAL" in ans.upper():
            blocker = "CRITICAL"
        elif "MAJOR" in ans.upper():
            blocker = "MAJOR"
        elif "MINOR" in ans.upper():
            blocker = "MINOR"
        else:
            blocker = "NONE"
    
    blocker_score = BLOCKER_WEIGHTS.get(blocker, 0)
    
    # Vector alignment: how well does this component align with project goals?
    # Derived from answers about HELP, STRENGTHEN, CHANGE
    helps = str(answers.get("HELPS", "")).upper()
    strengthen = str(answers.get("STRENGTHEN", ""))
    change = str(answers.get("CHANGE", "")).upper()
    
    vector = 0.5  # default
    if "ДА" in helps:
        vector += 0.3
    if "НЕТ" in change:
        vector += 0.1
    if strengthen:
        vector += 0.1
    
    # good/bad from heuristic analysis of answers
    good = 0.7  # default
    bad = 0.3
    
    if blocker == "NONE":
        good += 0.1
        bad -= 0.05
    if "ДА" in helps:
        good += 0.1
    if "НЕТ" in change:
        good += 0.05
    if strengthen:
        bad += 0.1  # needs work
    
    good = min(1.0, max(0.0, good))
    bad = min(1.0, max(0.0, bad))
    vector = min(1.0, max(0.0, vector))
    
    return {
        "element": name,
        "component": component,
        "author": author,
        "F": {
            "good": round(good, 2),
            "bad": round(bad, 2),
            "blocker": blocker,
            "blocker_score": blocker_score,
            "vector_alignment": round(vector, 2),
        },
        "checks": {key: answers.get(key, "") for _, (key, _) in QUESTIONS.items()},
    }


def main():
    parser = argparse.ArgumentParser(description="CHECK-EIGHT component evaluation")
    parser.add_argument("--name", required=True, help="Component name")
    parser.add_argument("--component", required=True, help="File path")
    parser.add_argument("--author", required=True, help="Author/source (AP200/AQ200)")
    parser.add_argument("--answers", help="JSON file with answers to 8 questions")
    parser.add_argument("--interactive", action="store_true", help="Ask questions interactively")
    args = parser.parse_args()
    
    answers = {}
    if args.answers:
        with open(args.answers) as f:
            answers = json.load(f)
    elif args.interactive:
        print(f"\n=== CHECK-EIGHT: {args.name} ({args.component}, {args.author}) ===\n")
        for qnum, (key, question) in QUESTIONS.items():
            print(f"{qnum}. [{key}] {question}")
            answers[key] = input("  → ").strip()
    else:
        print("Need --answers or --interactive")
        sys.exit(1)
    
    result = evaluate(args.name, args.component, args.author, answers)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    
    # Write to docs/audit/evaluations/
    out_dir = REPO / "docs" / "audit" / "evaluations"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{args.name.lower().replace(' ', '_')}.json"
    out_file.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(f"\nSaved to {out_file}")


if __name__ == "__main__":
    main()