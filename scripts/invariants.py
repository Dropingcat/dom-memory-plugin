#!/usr/bin/env python3
"""scripts/invariants.py — DORC Observer: 6 предикатов целостности DOM.

I1  single_purpose  — один purpose на claim (нет смешанных anatomy)
I2  no_duplication   — нет дубликатов claim_id в ledger
I3  under_5pct       — dom_chars / total_prompt_chars < 0.05
I4  no_extra_skills  — в промпте нет skills вне каталога
I5  has_metrics      — efficiency-metrics.json содержит все 7 ключей
I6  fail_open        — все hook'и перехватывают Exception и возвращают 0

Каждый предикат: (snapshots: list[dict], hooks: list[dict]) -> bool.
Fail-open: любая ошибка предиката возвращает True (не блокирует prompt).
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any


# ============================================================================
# I1: single purpose per claim
# ============================================================================
def check_I1_single_purpose(claims: list[dict]) -> bool:
    """Each claim has exactly one purpose in its anatomy."""
    try:
        for c in claims:
            anatomy = c.get("anatomy") or {}
            purpose = anatomy.get("purpose", "")
            if not purpose:
                continue  # claims without purpose are exempt (root/decision)
            # Multiple purposes separated by comma/semicolon = violation
            if isinstance(purpose, str) and (";" in purpose or "," in purpose):
                return False
        return True
    except Exception:
        return True  # fail-open


# ============================================================================
# I2: no duplication
# ============================================================================
def check_I2_no_duplication(claims: list[dict]) -> bool:
    """No duplicate claim_id in the ledger."""
    try:
        seen = set()
        for c in claims:
            cid = c.get("claim_id", "")
            if cid in seen:
                return False
            seen.add(cid)
        return True
    except Exception:
        return True


# ============================================================================
# I3: dom_chars / total < 5%
# ============================================================================
def check_I3_under_5pct(snapshots: list[dict]) -> bool:
    """DOM block chars < 5% of total prompt chars."""
    try:
        total = 0
        dom_chars = 0
        for s in snapshots:
            total += int(s.get("total_chars", 0))
            dom_chars += int(s.get("dom_chars", 0))
        if total == 0:
            return True  # no data = no violation
        ratio = dom_chars / total
        return ratio < 0.05
    except Exception:
        return True


# ============================================================================
# I4: no extra skills in prompt
# ============================================================================
def check_I4_no_extra_skills(snapshots: list[dict], catalog: list[str] | None = None) -> bool:
    """Skills injected in prompt are all in the known catalog."""
    try:
        if catalog is None:
            # Default catalog: skills that exist in opencode/skills/
            catalog_dir = Path(__file__).resolve().parents[1] / "opencode" / "skills"
            catalog = [d.name for d in catalog_dir.iterdir() if d.is_dir()] if catalog_dir.is_dir() else []
        for s in snapshots:
            injected = s.get("skills_injected", [])
            if isinstance(injected, str):
                injected = [injected]
            for skill in injected:
                if skill not in catalog:
                    return False
        return True
    except Exception:
        return True


# ============================================================================
# I5: has metrics
# ============================================================================
def check_I5_has_metrics(metrics: dict | None = None, metrics_path: Path | None = None) -> bool:
    """efficiency-metrics.json contains all 7 required keys.
    No metrics provided (None + no path) = vacuous pass (observer not configured)."""
    required = {
        "grain_count", "unique_grain_count", "connection_count",
        "orphan_ratio", "duplicate_rate", "fractal_max_depth",
        "session_step_count",
    }
    try:
        if metrics is None and metrics_path is not None and metrics_path.exists():
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        if metrics is None:
            return True  # no data = not checked = pass
        if not isinstance(metrics, dict):
            return False
        return required.issubset(metrics.keys())
    except Exception:
        return True


# ============================================================================
# I6: fail_open — every hook catches Exception and returns 0
# ============================================================================
def check_I6_fail_open(hooks: list[dict]) -> bool:
    """All registered hooks have try/except returning 0 on failure."""
    try:
        for h in hooks:
            # hook dict: {name: str, has_try: bool, returns_zero: bool}
            if not h.get("has_try", False):
                return False
            if not h.get("returns_zero", False):
                return False
        return True
    except Exception:
        return True


# ============================================================================
# Aggregate
# ============================================================================
ALL_INVARIANTS = {
    "I1_single_purpose": check_I1_single_purpose,
    "I2_no_duplication": check_I2_no_duplication,
    "I3_under_5pct": check_I3_under_5pct,
    "I4_no_extra_skills": check_I4_no_extra_skills,
    "I5_has_metrics": check_I5_has_metrics,
    "I6_fail_open": check_I6_fail_open,
}


def check_all(claims: list[dict] | None = None,
              snapshots: list[dict] | None = None,
              hooks: list[dict] | None = None,
              metrics: dict | None = None) -> dict[str, bool]:
    """Run all 6 invariants. Returns {name: bool}."""
    claims = claims or []
    snapshots = snapshots or []
    hooks = hooks or []
    results = {}
    for name, fn in ALL_INVARIANTS.items():
        try:
            if name == "I1_single_purpose":
                results[name] = fn(claims)
            elif name == "I2_no_duplication":
                results[name] = fn(claims)
            elif name == "I3_under_5pct":
                results[name] = fn(snapshots)
            elif name == "I4_no_extra_skills":
                results[name] = fn(snapshots)
            elif name == "I5_has_metrics":
                results[name] = fn(metrics)
            elif name == "I6_fail_open":
                results[name] = fn(hooks)
        except Exception:
            results[name] = True  # fail-open: invariant check itself never blocks
    return results


def violations(results: dict[str, bool]) -> list[str]:
    """Return list of invariant names that failed."""
    return [k for k, v in results.items() if not v]


def check_and_warn(claims=None, snapshots=None, hooks=None, metrics=None,
                   log_path: Path | None = None) -> dict[str, Any]:
    """Run all invariants, print violations to stderr, optionally log."""
    results = check_all(claims, snapshots, hooks, metrics)
    failed = violations(results)
    if failed:
        msg = "[DORC Observer] invariant violations: " + ", ".join(failed)
        print(msg, file=__import__("sys").stderr)
        if log_path:
            try:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                with log_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"event": "dorc_violation", "failed": failed}) + "\n")
            except Exception:
                pass
    return results


# ============================================================================
# CLI
# ============================================================================
def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="DORC Observer: check DOM invariants")
    p.add_argument("--metrics-file", type=Path, default=None,
                   help="efficiency-metrics.json path")
    p.add_argument("--claims-json", type=Path, default=None,
                   help="claims dump JSON")
    p.add_argument("--quiet", action="store_true", help="no stderr output")
    p.add_argument("--json", action="store_true", help="print JSON result")
    args = p.parse_args(argv)

    metrics = None
    if args.metrics_file and args.metrics_file.exists():
        metrics = json.loads(args.metrics_file.read_text(encoding="utf-8"))

    claims = []
    if args.claims_json and args.claims_json.exists():
        claims = json.loads(args.claims_json.read_text(encoding="utf-8"))

    results = check_all(claims=claims, metrics=metrics)
    failed = violations(results)

    if args.json:
        print(json.dumps({"invariants": results, "violations": failed, "ok": not failed},
                         ensure_ascii=False, indent=2))
    elif not args.quiet:
        print(f"DORC Observer: {len(failed)} violations")
        for k, v in results.items():
            print(f"  {'OK ' if v else 'FAIL'} {k}")

    return 1 if failed else 0


if __name__ == "__main__":
    import sys
    sys.exit(main())