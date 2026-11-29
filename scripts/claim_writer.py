#!/usr/bin/env python3
"""scripts/claim_writer.py — CLI для записи claims в DOM через MCP, без ручного typing.

Автоматизация: python scripts/claim_writer.py --type concept --purpose heuristic_trace [...]

Режимы:
  --type    Тип claim (text|concept|decision|data|quote|formula|code)
  --direct  Прямой вызов dom_claim через subprocess (opencode factory dom-claim)
  --mcp     Генерация JSON-запроса для MCP (для вставки в execute)
  --dry     Только показать, что будет записано (без записи)

Примеры:
  python scripts/claim_writer.py --type concept --purpose heuristic_contract --text "E14: Overkill Check" --plan-task П2.1 --keywords E14,overkill
  python scripts/claim_writer.py --type decision --purpose audit_acceptance --text "E22 findings accepted" --rationale "All fixed" --plan-task П2.6
  python scripts/claim_writer.py --type text --purpose heuristic_trace --text "PXI test run" --evidence ref=claim:abc,locator=test
  python scripts/claim_writer.py --direct --dry  # показать формат вызова
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Schema: поля dom_claim по типу
# ---------------------------------------------------------------------------

CLAIM_SCHEMA: dict[str, list[dict]] = {
    "text": [
        {"name": "classification", "short": "-c", "help": "factual|interpretation"},
    ],
    "concept": [
        {"name": "definition", "short": "-d", "help": "Определение концепта"},
    ],
    "decision": [
        {"name": "rationale", "short": "-r", "help": "Почему принято решение"},
        {"name": "alternatives", "short": "-a", "help": "Рассмотренные альтернативы (JSON list)"},
    ],
    "data": [
        {"name": "method", "short": "-m", "help": "Метод получения данных"},
        {"name": "artifact_ref", "short": "-ref", "help": "Ссылка на артефакт"},
    ],
    "quote": [
        {"name": "source_ref", "short": "-src", "help": "Источник цитаты"},
    ],
    "formula": [
        {"name": "expression", "short": "-e", "help": "Формула"},
    ],
    "code": [
        {"name": "repository_ref", "short": "-repo", "help": "Репозиторий"},
        {"name": "relative_path", "short": "-f", "help": "Путь к файлу"},
    ],
}

COMMON_FIELDS = [
    {"name": "type", "required": True, "help": "Тип claim"},
    {"name": "text", "required": True, "help": "Текст claim (body)"},
    {"name": "purpose", "required": False, "help": "Назначение claim"},
    {"name": "plan_task", "short": "-pt", "required": False, "help": "План-айтем (П1.2 или branch code)"},
    {"name": "branch", "short": "-b", "required": False, "help": "Ветка (если не указан plan_task)"},
    {"name": "keywords", "short": "-k", "required": False, "help": "Ключевые слова (через запятую)"},
    {"name": "evidence", "short": "-ev", "required": False, "help": "Evidence (ref=...,locator=...)"},
]


# ---------------------------------------------------------------------------
# Построение аргументов для dom_claim
# ---------------------------------------------------------------------------

def _parse_evidence(raw: str) -> list[dict] | None:
    """'ref=claim:abc,locator=test' -> [{'ref': 'claim:abc', 'locator': 'test'}]"""
    if not raw:
        return None
    items = []
    for part in raw.split(";"):
        entry: dict[str, str] = {}
        for kv in part.split(","):
            if "=" in kv:
                k, v = kv.split("=", 1)
                entry[k.strip()] = v.strip()
        if entry:
            items.append(entry)
    return items if items else None


def _parse_keywords(raw: str) -> list[str] | None:
    """'audit,e22,eanchor' -> ['audit', 'e22', 'eanchor']"""
    if not raw:
        return None
    return [k.strip() for k in raw.split(",") if k.strip()] or None


def _parse_json_list(raw: str) -> list[Any] | None:
    """'["a", "b"]' -> ['a', 'b']"""
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return [raw]


def build_claim_kwargs(args: argparse.Namespace) -> dict[str, Any]:
    """Собирает kwargs для dom_claim из CLI args."""
    kwargs: dict[str, Any] = {
        "type": args.type,
        "text": args.text,
    }

    if args.purpose:
        kwargs["purpose"] = args.purpose
    if args.plan_task:
        kwargs["plan_task"] = args.plan_task
    if args.branch:
        kwargs["branch"] = args.branch

    kw = _parse_keywords(args.keywords)
    if kw:
        kwargs["keywords"] = kw

    ev = _parse_evidence(args.evidence)
    if ev:
        kwargs["evidence"] = ev

    # Type-specific поля
    if args.type == "text" and args.classification:
        kwargs["classification"] = args.classification
    if args.type == "concept" and args.definition:
        kwargs["definition"] = args.definition
    if args.type == "decision" and args.rationale:
        kwargs["rationale"] = args.rationale
    if args.type == "decision" and args.alternatives:
        alts = _parse_json_list(args.alternatives)
        if alts:
            kwargs["alternatives"] = alts
    if args.type == "data" and args.method:
        kwargs["method"] = args.method
    if args.type == "data" and args.artifact_ref:
        kwargs["artifact_ref"] = args.artifact_ref
    if args.type == "quote" and args.source_ref:
        kwargs["source_ref"] = args.source_ref
    if args.type == "formula" and args.expression:
        kwargs["expression"] = args.expression
    if args.type == "code" and args.repository_ref:
        kwargs["repository_ref"] = args.repository_ref
    if args.type == "code" and args.relative_path:
        kwargs["relative_path"] = args.relative_path

    # Мета-данные
    kwargs["_meta"] = {
        "source": "claim_writer",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    return kwargs


# ---------------------------------------------------------------------------
# Режимы вывода
# ---------------------------------------------------------------------------


def output_mcp(kwargs: dict[str, Any]) -> str:
    """JSON-запрос для вставки в execute: tools['dom-memory'].dom_claim({...})"""
    # Убираем _meta (внутреннее)
    clean = {k: v for k, v in kwargs.items() if not k.startswith("_")}
    return json.dumps(clean, ensure_ascii=False, indent=2)


def output_direct(kwargs: dict[str, Any], dry: bool = False) -> int:
    """Прямой вызов opencode factory dom-claim (если CLI доступен)."""
    # Убираем _meta
    clean = {k: v for k, v in kwargs.items() if not k.startswith("_")}

    if dry:
        print("[DRY-RUN] opencode factory dom-claim would send:")
        print(json.dumps(clean, ensure_ascii=False, indent=2))
        return 0

    try:
        result = subprocess.run(
            ["opencode", "factory", "dom-claim", json.dumps(clean)],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode == 0:
            parsed = json.loads(result.stdout)
            print(f"OK: {parsed.get('status', '?')} — claim_id={parsed.get('claim_id', '?')[:12]}")
            return 0
        else:
            print(f"ERROR: {result.stderr[:300]}", file=sys.stderr)
            return 1
    except FileNotFoundError:
        print("WARN: 'opencode' CLI not found. Use --mcp to get the JSON instead.", file=sys.stderr)
        return 2
    except (subprocess.TimeoutExpired, json.JSONDecodeError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


def auto_detect_type(text: str) -> str:
    """Угадывает тип claim по тексту."""
    if text.startswith("E14") or text.startswith("E15") or text.startswith("E16") or \
       text.startswith("E17") or text.startswith("E18") or text.startswith("E19") or \
       text.startswith("E20") or text.startswith("E21") or text.startswith("E22"):
        return "concept"
    if "verdict" in text.lower() or "reject" in text.lower() or "adopt" in text.lower():
        return "decision"
    if "test" in text.lower() and ("trace" in text.lower() or "run" in text.lower()):
        return "text"
    if "определение" in text.lower() or "definition" in text.lower():
        return "concept"
    return "text"


# ---------------------------------------------------------------------------
# Шаблоны для частых случаев
# ---------------------------------------------------------------------------

TEMPLATES: dict[str, dict[str, Any]] = {
    "heuristic-trace": {
        "type": "text",
        "purpose": "heuristic_trace",
        "help": "Запись результата прогона эвристик",
    },
    "heuristic-contract": {
        "type": "concept",
        "purpose": "heuristic_contract",
        "help": "Определение эвристики",
    },
    "audit-acceptance": {
        "type": "decision",
        "purpose": "audit_acceptance",
        "help": "Принятие результатов аудита",
    },
    "spec-variant": {
        "type": "concept",
        "purpose": "spec_variant",
        "help": "Новый концепт для оценки",
    },
    "architecture": {
        "type": "concept",
        "purpose": "architecture",
        "help": "Архитектурное решение",
    },
}


def apply_template(template_name: str, args: argparse.Namespace) -> argparse.Namespace:
    """Применяет шаблон: заполняет type и purpose, если не заданы явно."""
    tpl = TEMPLATES.get(template_name)
    if tpl is None:
        print(f"WARN: unknown template '{template_name}', ignoring", file=sys.stderr)
        return args
    if not args.type:
        args.type = tpl["type"]
    if not args.purpose:
        args.purpose = tpl["purpose"]
    return args


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="Claim Writer — CLI для записи claims в DOM",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )

    # Mode
    ap.add_argument("--direct", action="store_true", help="Прямой вызов через opencode CLI")
    ap.add_argument("--mcp", action="store_true", help="Вывод JSON для MCP execute")
    ap.add_argument("--dry", action="store_true", help="Только показать (без записи)")
    ap.add_argument("--auto", action="store_true", help="Авто-определение типа по тексту")
    ap.add_argument("--template", "-t", choices=list(TEMPLATES.keys()), default="",
                    help="Шаблон: заполняет type + purpose")

    # Common fields
    ap.add_argument("--type", required=False, choices=list(CLAIM_SCHEMA.keys()),
                    help="Тип claim (опционально при --auto или --template)")
    ap.add_argument("--text", required=True, help="Текст claim")
    ap.add_argument("--purpose", default="", help="Назначение")
    ap.add_argument("--plan-task", "--pt", default="", help="План-айтем (П1.2)")
    ap.add_argument("--branch", "-b", default="main", help="Ветка DOM")
    ap.add_argument("--keywords", "-k", default="", help="Ключевые слова через запятую")
    ap.add_argument("--evidence", "-ev", default="", help="Evidence: ref=...,locator=... (; для нескольких)")

    # Type-specific (--required убран — теперь опционально)
    ap.add_argument("--classification", "-c", default="", help="text: factual|interpretation")
    ap.add_argument("--definition", "-d", default="", help="concept: определение")
    ap.add_argument("--rationale", "-r", default="", help="decision: rationale")
    ap.add_argument("--alternatives", "-a", default="", help="decision: альтернативы JSON list")
    ap.add_argument("--method", "-m", default="", help="data: метод")
    ap.add_argument("--artifact-ref", "--ref", default="", help="data/quote: ссылка")
    ap.add_argument("--source-ref", "-src", default="", help="quote: источник")
    ap.add_argument("--expression", "-e", default="", help="formula: выражение")
    ap.add_argument("--repository-ref", "--repo", default="", help="code: репозиторий")
    ap.add_argument("--relative-path", "-f", default="", help="code: путь к файлу")

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    # Apply template
    if args.template:
        args = apply_template(args.template, args)

    # Auto-detect type
    if args.auto and not args.type:
        args.type = auto_detect_type(args.text)
        print(f"[auto] detected type: {args.type}", file=sys.stderr)

    # Validate type set
    if not args.type:
        print("ERROR: --type required. Use --auto, --template, or specify --type", file=sys.stderr)
        return 1

    # Build kwargs
    try:
        kwargs = build_claim_kwargs(args)
    except Exception as e:
        print(f"ERROR building kwargs: {e}", file=sys.stderr)
        return 1

    # Output mode
    if args.mcp:
        print(output_mcp(kwargs))
        return 0

    if args.direct or args.dry:
        return output_direct(kwargs, args.dry)

    # Default: human-readable preview
    print("=" * 60)
    print(f"Claim Writer — {args.type} / {args.purpose or '(no purpose)'}")
    print("=" * 60)
    print(f"  Text:     {args.text[:80]}...")
    print(f"  Plan:     {args.plan_task or '(none)'}")
    print(f"  Branch:   {args.branch}")
    if args.keywords:
        print(f"  Keywords: {args.keywords}")
    print()
    print("  To write this claim, run with --direct or --mcp:")
    print(f"    python scripts/claim_writer.py --direct --type {args.type} --purpose {args.purpose} --text \"{args.text[:40]}...\"")
    print()

    return 0


if __name__ == "__main__":
    sys.exit(main())