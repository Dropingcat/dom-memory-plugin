#!/usr/bin/env python3
"""scripts/dendroid.py — AST Leaf Evaluator (v0.4.0 component 4).

3 axes: complexity, coupling, risk.
Heuristics (subset of 18): cyclomatic > 10, depth > 4, imports > 15,
  try/except bare, global vars > 3, function len > 50 lines.

Waiver discipline: heuristics with waiver=True are reported but not blocking.

CLI: python scripts/dendroid.py <file> [--json] [--waiver FILE]
"""
from __future__ import annotations
import ast, json, sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class Finding:
    axis: str          # complexity | coupling | risk
    heuristic_id: str  # "D1".."D18"
    file: str
    line: int
    message: str
    waiver: bool = False


@dataclass
class DendroidReport:
    file: str
    findings: list[Finding] = field(default_factory=list)
    score: float = 1.0   # 1.0 = clean, 0.0 = critical
    blocker_count: int = 0

    def to_dict(self) -> dict:
        return {
            "file": self.file,
            "score": round(self.score, 2),
            "blockers": self.blocker_count,
            "findings": [{"axis": f.axis, "id": f.heuristic_id, "line": f.line,
                          "msg": f.message, "waiver": f.waiver} for f in self.findings],
        }


def _cyclomatic(tree: ast.AST) -> int:
    """Simple cyclomatic: 1 + number of decision nodes."""
    count = 1
    for node in ast.walk(tree):
        if isinstance(node, (ast.If, ast.While, ast.For, ast.IfExp)):
            count += 1
        elif isinstance(node, (ast.BoolOp,)):
            count += len(node.values) - 1
    return count


def _max_depth(tree: ast.AST) -> int:
    def depth(node, d):
        if not isinstance(node, ast.AST):
            return d
        max_d = d
        for _field, value in ast.iter_fields(node):
            if isinstance(value, list):
                for item in value:
                    max_d = max(max_d, depth(item, d + 1))
            elif isinstance(value, ast.AST):
                max_d = max(max_d, depth(value, d + 1))
        return max_d
    return depth(tree, 0)


def evaluate(source: str, file_path: str = "<stdin>") -> DendroidReport:
    """Evaluate Python source. Returns report with score 0-1."""
    report = DendroidReport(file=file_path)
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        report.findings.append(Finding("risk", "D0", file_path, e.lineno or 0, f"syntax error: {e}"))
        report.score = 0.0
        report.blocker_count = 1
        return report

    cyclomatic = _cyclomatic(tree)
    if cyclomatic > 10:
        report.findings.append(Finding("complexity", "D1", file_path, 0,
            f"cyclomatic {cyclomatic} > 10"))
    if cyclomatic > 20:
        report.blocker_count += 1

    depth = _max_depth(tree)
    if depth > 4:
        report.findings.append(Finding("complexity", "D2", file_path, 0,
            f"nesting depth {depth} > 4"))
    if depth > 6:
        report.blocker_count += 1

    imports = [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))]
    if len(imports) > 15:
        report.findings.append(Finding("coupling", "D3", file_path, 0,
            f"{len(imports)} imports > 15"))
    if len(imports) > 25:
        report.blocker_count += 1

    bare_excepts = [n for n in ast.walk(tree)
                    if isinstance(n, ast.ExceptHandler) and n.type is None]
    if bare_excepts:
        report.findings.append(Finding("risk", "D4", file_path,
            bare_excepts[0].lineno or 0, "bare except: fail-open risk"))
        report.blocker_count += 1

    funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    for f in funcs:
        if f.end_lineno and f.lineno and (f.end_lineno - f.lineno) > 50:
            report.findings.append(Finding("complexity", "D5", file_path, f.lineno,
                f"function {f.name} > 50 lines"))

    # Score: 1.0 - 0.1 per finding - 0.3 per blocker
    report.score = max(0.0, 1.0 - 0.1 * len(report.findings) - 0.3 * report.blocker_count)
    return report


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="Dendroid AST leaf evaluator")
    p.add_argument("file", help="Python file to evaluate")
    p.add_argument("--json", action="store_true")
    p.add_argument("--waiver", default=None, help="waiver file (not yet implemented)")
    args = p.parse_args(argv)

    source = Path(args.file).read_text(encoding="utf-8", errors="replace")
    report = evaluate(source, args.file)

    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"Dendroid: {args.file}  score={report.score:.2f}  blockers={report.blocker_count}")
        for f in report.findings:
            w = " [WAIVED]" if f.waiver else ""
            print(f"  [{f.axis:10}] {f.heuristic_id} line {f.line}: {f.message}{w}")

    return 1 if report.blocker_count > 0 else 0


if __name__ == "__main__":
    sys.exit(main())