#!/usr/bin/env python3
"""scripts/tools/adversarial_auditor.py — E22 Adversarial Auditor.

Трёхуровневый аудит кода и архитектуры:

  L1 — Статический анализ (AST, импорты, структура)
  L2 — Factory audit (factory_external_audit + factory_audit_trace)
  L3 — E22 subagent audit (логика, security, completeness)

Usage:
  python scripts/tools/adversarial_auditor.py scripts/bridge_mapper.py
  python scripts/tools/adversarial_auditor.py scripts/bridge_mapper.py --level 3 --json
  python scripts/tools/adversarial_auditor.py scripts/ --level 1  # вся директория
  python scripts/tools/adversarial_auditor.py scripts/claim_writer.py --level 2
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# L1 — Static analysis (AST-based)
# ---------------------------------------------------------------------------

@dataclass
class L1Finding:
    severity: str  # Critical | Important | Minor
    category: str  # logic | security | style | structure
    file: str
    line: int
    message: str
    code: str = ""


_L1_CHECKS: list[dict] = [
    {"code": "S001", "pattern": r"eval\(", "severity": "Critical", "category": "security", "msg": "eval() detected"},
    {"code": "S002", "pattern": r"exec\(", "severity": "Critical", "category": "security", "msg": "exec() detected"},
    {"code": "S003", "pattern": r"subprocess\.(?!run)", "severity": "Important", "category": "security", "msg": "subprocess without run()"},
    {"code": "S004", "pattern": r"__import__\(", "severity": "Important", "category": "security", "msg": "dynamic import"},
    {"code": "L001", "pattern": r"hash\([^)]+\)", "severity": "Important", "category": "logic", "msg": "hash() is non-deterministic (PYTHONHASHSEED)"},
    {"code": "L002", "pattern": r"except\s*:", "severity": "Important", "category": "logic", "msg": "bare except — may swallow unexpected errors"},
    {"code": "L003", "pattern": r"bool\(\s*[\"']", "severity": "Important", "category": "logic", "msg": "bool('string') is always True"},
    {"code": "L004", "pattern": r"print\([^)]*file\s*=\s*sys\.stderr\)", "severity": "Minor", "category": "style", "msg": "direct stderr print — consider logging"},
    {"code": "L005", "pattern": r"\bpass\b", "severity": "Minor", "category": "style", "msg": "pass statement (TODO/incomplete)"},
    {"code": "L006", "pattern": r"#\s*TODO", "severity": "Minor", "category": "style", "msg": "TODO comment"},
    {"code": "L007", "pattern": r"#\s*FIXME", "severity": "Important", "category": "style", "msg": "FIXME comment"},
    {"code": "L008", "pattern": r"import\s+\*", "severity": "Important", "category": "style", "msg": "wildcard import"},
]


def _scan_file(path: Path) -> list[L1Finding]:
    """Сканирует один файл регулярками + AST."""
    findings: list[L1Finding] = []
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return [L1Finding("Minor", "structure", str(path), 0, "cannot read file")]

    # Regex checks
    for check in _L1_CHECKS:
        for i, line in enumerate(text.splitlines(), 1):
            m = re.search(check["pattern"], line)
            if m:
                findings.append(L1Finding(
                    severity=check["severity"],
                    category=check["category"],
                    file=str(path),
                    line=i,
                    message=check["msg"],
                    code=check["code"],
                ))

    # AST — проверка структуры (количество функций, классов)
    try:
        tree = ast.parse(text)
        funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
        classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
        if len(funcs) > 30:
            findings.append(L1Finding("Minor", "structure", str(path), 0,
                                      f"{len(funcs)} functions (>30)"))
        if not classes and len(funcs) > 5 and "module" not in str(path):
            pass  # допустимо для модулей
        # Check for missing docstring
        if isinstance(tree.body[0], ast.Expr) and isinstance(tree.body[0].value, ast.Constant):
            pass  # has module docstring
        else:
            findings.append(L1Finding("Minor", "structure", str(path), 1,
                                      "missing module docstring"))
    except SyntaxError as e:
        findings.append(L1Finding("Critical", "structure", str(path), e.lineno or 0,
                                  f"SyntaxError: {e.msg}"))

    # File metrics
    loc = len(text.splitlines())
    if loc > 500:
        findings.append(L1Finding("Minor", "structure", str(path), 0,
                                  f"{loc} lines (>500)"))
    elif loc > 200:
        findings.append(L1Finding("Minor", "structure", str(path), 0,
                                  f"{loc} lines (>200, consider splitting)"))

    return findings


def _static_audit(target: Path) -> dict[str, Any]:
    """L1: статический анализ файла/директории."""
    findings: list[L1Finding] = []
    files_scanned = 0
    if target.is_file():
        files_scanned += 1
        findings.extend(_scan_file(target))
    elif target.is_dir():
        for py_file in sorted(target.rglob("*.py")):
            files_scanned += 1
            findings.extend(_scan_file(py_file))

    by_severity: dict[str, int] = {}
    for f in findings:
        by_severity[f.severity] = by_severity.get(f.severity, 0) + 1

    return {
        "level": "L1",
        "files_scanned": files_scanned,
        "findings_count": len(findings),
        "by_severity": by_severity,
        "findings": [{"severity": f.severity, "category": f.category,
                       "file": Path(f.file).name, "line": f.line,
                       "code": f.code, "message": f.message}
                      for f in findings],
    }


# ---------------------------------------------------------------------------
# L2 — Factory audit
# ---------------------------------------------------------------------------

def _factory_audit() -> dict[str, Any]:
    """L2: запускает factory_external_audit через MCP (имитация вызова)."""
    # Вместо реального MCP — запускаем подпроцесс или возвращаем заглушку
    try:
        result = subprocess.run(
            ["opencode", "factory", "external-audit"],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            return {
                "level": "L2",
                "status": "ok",
                "output": result.stdout[:500],
            }
        return {"level": "L2", "status": "error", "error": result.stderr[:200]}
    except FileNotFoundError:
        return {"level": "L2", "status": "skipped", "reason": "opencode CLI not available"}
    except (subprocess.TimeoutExpired, Exception) as e:
        return {"level": "L2", "status": "error", "error": str(e)[:200]}


# ---------------------------------------------------------------------------
# L3 — E22 subagent audit (генерация промпта)
# ---------------------------------------------------------------------------

_E22_SCOPE_HELP = {
    "logic": "Проверка логики: completeness, gaps, edge cases, determinism, fail-open",
    "security": "Проверка безопасности: injection, eval, subprocess, regex DoS, path traversal",
    "structure": "Проверка структуры: coupling, cohesion, LOC, naming, conventions",
    "provenance": "Проверка прослеживаемости: rationale для каждого решения, provenance chain",
    "all": "Полный аудит по всем направлениям",
}


def _build_e22_prompt(target_path: str, scope: str) -> str:
    """Строит промпт для E22 Adversarial Auditor subagent."""
    try:
        content = Path(target_path).read_text(encoding="utf-8")
    except Exception as e:
        content = f"<cannot read file: {e}>"

    return f"""[E22 Adversarial Auditor]
target: {target_path}
scope: {scope}
content:

```python
{content[:4000]}
```

Requirements to audit ({_E22_SCOPE_HELP.get(scope, 'full audit')}):
1. LOGIC: completeness, edge cases, determinism
2. GAPS: what paths are untested, what data is dropped
3. SECURITY: injection vectors, dangerous calls
4. PROVENANCE: is every decision traceable?
5. RECOMMENDATIONS: concrete fixes

Report format:
- Critical (Must Fix)
- Important (Should Fix)
- Minor (Nice to Have)
- Completeness: X/Y fields mapped
- Security: vulnerabilities found / verified safe
"""


def _e22_audit(target_path: str, scope: str) -> dict[str, Any]:
    """L3: генерирует E22-промпт (subagent делает LLM-анализ)."""
    prompt = _build_e22_prompt(target_path, scope)
    return {
        "level": "L3",
        "prompt_length": len(prompt),
        "scope": scope,
        "prompt": prompt,
        "note": "Copy this prompt into a subagent or LLM call for analysis",
    }


# ---------------------------------------------------------------------------
# Главный orchestrator
# ---------------------------------------------------------------------------

def run_audit(target: Path, levels: set[int], scope: str = "all",
              json_output: bool = False, output_file: str | None = None) -> dict[str, Any]:
    """Запускает выбранные уровни аудита."""
    result: dict[str, Any] = {
        "target": str(target),
        "levels": sorted(levels),
        "scope": scope,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "results": [],
    }

    if 1 in levels:
        r = _static_audit(target)
        result["results"].append(r)
    if 2 in levels:
        r = _factory_audit()
        result["results"].append(r)
    if 3 in levels:
        r = _e22_audit(str(target), scope)
        result["results"].append(r)

    # Aggregate
    total_findings = sum(
        r.get("findings_count", 0) for r in result["results"]
    )
    result["total_findings"] = total_findings

    # Determine worst severity
    all_sev: dict[str, int] = {}
    for r in result["results"]:
        for s, c in r.get("by_severity", {}).items():
            all_sev[s] = all_sev.get(s, 0) + c

    if all_sev.get("Critical", 0) > 0:
        result["worst_severity"] = "Critical"
    elif all_sev.get("Important", 0) > 0:
        result["worst_severity"] = "Important"
    elif all_sev.get("Minor", 0) > 0:
        result["worst_severity"] = "Minor"
    else:
        result["worst_severity"] = "Clean"

    result["summary"] = f"{total_findings} findings, worst: {result['worst_severity']}"

    # Output
    if json_output:
        text = json.dumps(result, ensure_ascii=False, indent=2)
    else:
        text = _format_human(result)

    if output_file:
        Path(output_file).write_text(text, encoding="utf-8")
        print(f"Report written to {output_file}")

    return result


def _format_human(result: dict[str, Any]) -> str:
    """Человекочитаемый вывод."""
    lines = []
    lines.append("=" * 60)
    lines.append(f"Adversarial Auditor — {result['target']}")
    lines.append(f"Levels: {result['levels']}  Scope: {result['scope']}")
    lines.append(f"Summary: {result['summary']}")
    lines.append("=" * 60)

    for r in result["results"]:
        lines.append(f"\n--- Level {r.get('level', '?')} ---")
        if r.get("status") == "skipped":
            lines.append(f"  SKIPPED: {r.get('reason', '')}")
            continue
        if r.get("files_scanned", 0) > 0:
            lines.append(f"  Files scanned: {r['files_scanned']}")
        if r.get("findings_count", 0) > 0:
            lines.append(f"  Findings: {r['findings_count']}")
            for s in ("Critical", "Important", "Minor"):
                count = r.get("by_severity", {}).get(s, 0)
                if count > 0:
                    lines.append(f"    {s}: {count}")
            for f in r.get("findings", []):
                severity_tag = {"Critical": "[CR]", "Important": "[IM]", "Minor": "[MN]"}.get(f["severity"], "[?]")
                lines.append(f"  {severity_tag} {f['code']:6s} {f['file']}:{f['line']} — {f['message']}")
        if r.get("prompt"):
            lines.append(f"\n  E22 Prompt ({r.get('scope', '?')}, {r.get('prompt_length', 0)} chars):")
            lines.append(f"  {r['prompt'][:200]}...")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="E22 Adversarial Auditor — 3-level code audit",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("target", nargs="?", default="scripts/",
                    help="Файл или директория для аудита (default: scripts/)")
    ap.add_argument("--level", "-l", type=int, nargs="+", choices=[1, 2, 3], default=[1],
                    help="Уровни аудита: 1=static, 2=factory, 3=E22 (default: 1)")
    ap.add_argument("--scope", "-s", default="all",
                    choices=["logic", "security", "structure", "provenance", "all"],
                    help="Область для L3 (default: all)")
    ap.add_argument("--json", "-j", action="store_true",
                    help="JSON output")
    ap.add_argument("--output", "-o", default="",
                    help="Сохранить отчёт в файл")
    ap.add_argument("--verbose", "-v", action="store_true",
                    help="Подробный вывод")

    args = ap.parse_args(argv)

    target = Path(args.target)
    if not target.exists():
        print(f"ERROR: {target} not found", file=sys.stderr)
        return 1

    levels = set(args.level)
    result = run_audit(
        target=target,
        levels=levels,
        scope=args.scope,
        json_output=args.json,
        output_file=args.output or None,
    )

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(_format_human(result))

    # Exit code: Critical → 2, Important → 1, Clean → 0
    sev = result.get("worst_severity", "Clean")
    return {"Critical": 2, "Important": 1, "Minor": 0, "Clean": 0}.get(sev, 0)


if __name__ == "__main__":
    sys.exit(main())