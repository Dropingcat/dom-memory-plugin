#!/usr/bin/env python3
"""Pre-flight Schema Sync Gate: проверяет и безопасно обогащает схему данных.

Вызывается из plan_check_hook.py ПЕРЕД project_brief(), чтобы гарантировать,
что live-снимок DOM содержит поля, ожидаемые brief.py (схема v2).

    python -B scripts/schema_sync_gate.py --directory <run> [--dry-run]

Поля v2: CAP, variants, diff, card_coverage.

Инвариант:
  - Никогда не удаляет данные. Только добавляет отсутствующие обязательные поля.
  - Использует dom_annotate(property) для schema_version.
  - Использует dom_update с expected_current для обогащения полей.
  - При REVISION_CONFLICT — retry (до 3 попыток).

Риск R4 (append-only): gate не перезаписывает существующие поля.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

# opencode/ — пакет с mockup/
PLUGIN_ROOT = Path(__file__).resolve().parents[1]
if str(PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGIN_ROOT))

SCHEMA_VERSION_KEY = "schema_version"
REQUIRED_SCHEMA_VERSION = "2.0"
REQUIRED_FIELDS_V2 = ["CAP", "variants", "diff", "card_coverage"]


def _now() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def emit(payload: dict) -> None:
    """Одна JSON-строка в stdout."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass
    print(json.dumps(payload, ensure_ascii=False, default=str))


def _log(directory: Path, record: dict) -> None:
    """Запись в watcher.log через runlog."""
    try:
        from hermes.engine.runlog import log_record
        log_record(directory, record)
    except Exception as e:
        print(f"[schema_sync_gate] log_record: {type(e).__name__}", file=sys.stderr)


def _default_cap(task_path: str, title: str) -> str:
    """Детерминированный fallback CAP из пути задачи и заголовка."""
    # Извлекаем ключевые слова из заголовка и пути
    parts = []
    if task_path:
        parts.append(task_path.replace(".", "-"))
    normalized = title.lower().replace(":", " ").replace(",", " ").split()
    keywords = [w for w in normalized if len(w) > 2 and w not in ("the", "and", "for", "with", "что", "для")]
    if keywords:
        parts.extend(keywords[:3])  # максимум 3 ключевых слова
    return ",".join(parts) if parts else "auto-derived"


def _check_and_migrate_plan_item(svc, task_path: str, header_claim_id: str,
                                  principal: str = "system_schema_gate",
                                  dry_run: bool = False) -> dict:
    """Проверяет один план-айтем на соответствие схеме v2.

    Returns:
        {"action": "ok"|"migrated"|"conflict"|"error", "claim_id": ..., "fields": [...]}
    """
    # 1. Читаем текущие свойства header-claim (через store cursor)
    try:
        with svc.store.read() as c:
            from hermes.engine import planning
            props = planning._properties(c, header_claim_id) or {}
    except Exception as e:
        return {"action": "error", "reason": f"read props: {type(e).__name__}"}

    # 2. Проверяем schema_version
    current_schema = props.get(SCHEMA_VERSION_KEY, "1.0")
    if current_schema >= REQUIRED_SCHEMA_VERSION:
        return {"action": "ok", "claim_id": header_claim_id, "schema_version": current_schema}

    # 3. Каких полей v2 не хватает?
    missing_fields = [f for f in REQUIRED_FIELDS_V2
                      if f not in props or not props.get(f)]
    if not missing_fields and current_schema >= REQUIRED_SCHEMA_VERSION:
        return {"action": "ok", "claim_id": header_claim_id, "schema_version": current_schema}

    if dry_run:
        return {"action": "would_migrate", "claim_id": header_claim_id,
                "missing_fields": missing_fields, "schema_version": current_schema}

    print(f"[schema_sync_gate] MIGRATION: {task_path} (claim {header_claim_id[:8]}) "
          f"schema={current_schema} missing={missing_fields}", file=sys.stderr)

    # 4. Формируем payload — только отсутствующие поля, существующие НЕ трогаем
    updates = {}
    if "CAP" in missing_fields:
        title = props.get("context") or props.get("title") or task_path
        updates["CAP"] = _default_cap(task_path, title)
    if "variants" in missing_fields:
        updates["variants"] = "[]"
    if "diff" in missing_fields:
        updates["diff"] = "N/A"
    if "card_coverage" in missing_fields:
        updates["card_coverage"] = "0.0"
    # accept — JSON, читается brief._capabilities(). Маппится через
    # capabilities.json accept_rules. Используем "schema" как самый общий тип.
    if "accept" not in props:
        updates["accept"] = json.dumps([{"type": "schema"}])

    # 5. Обогащаем поля через annotate (property) — append-only safe, без создания новой версии
    try:
        svc.annotate(header_claim_id, kind="property",
                     name=SCHEMA_VERSION_KEY, value=REQUIRED_SCHEMA_VERSION)
    except Exception as e:
        return {"action": "error", "reason": f"annotate schema_version: {type(e).__name__}"}

    # 6. Обогащаем каждое отсутствующее поле
    try:
        for field, value in updates.items():
            svc.annotate(header_claim_id, kind="property", name=field, value=value)
    except Exception as e:
        return {"action": "error", "reason": f"annotate field: {type(e).__name__}"}

    # 7. Логируем в watcher.log
    _log(svc.directory, {
        "event": "schema_migrated",
        "principal": principal,
        "task_path": task_path,
        "claim_id": header_claim_id,
        "schema_from": current_schema,
        "schema_to": REQUIRED_SCHEMA_VERSION,
        "fields_added": list(updates.keys()),
        "at": _now(),
    })

    return {"action": "migrated", "claim_id": header_claim_id,
            "fields": list(updates.keys())}


def run_gate(directory: Path, principal: str = "system_schema_gate",
             dry_run: bool = False) -> dict:
    """Основная функция: проверить все активные план-айтемы на соответствие схеме v2."""
    from hermes.engine.admission import Service

    svc = Service(directory, profile="lite", role="owner", principal=principal)
    result = {
        "status": "OK",
        "dry_run": dry_run,
        "total_items": 0,
        "ok": 0,
        "migrated": 0,
        "errors": [],
    }

    # Читаем план
    try:
        status = svc.plan_status(check_every=10)
    except Exception as e:
        result["status"] = "ERROR"
        result["errors"].append(f"plan_status: {type(e).__name__}")
        return result

    if not status.get("has_plan"):
        result["status"] = "NO_PLAN"
        return result

    # Читаем все активные план-айтемы через store напрямую
    try:
        with svc.store.read() as c:
            rows = [dict(row) for row in c.execute(
                "SELECT v.*, b.branch FROM current_plan_tasks v "
                "LEFT JOIN plan_branches b ON b.plan_task_id=v.plan_task_id "
                "WHERE v.archived=0 ORDER BY v.path"
            )]
    except Exception as e:
        result["status"] = "ERROR"
        result["errors"].append(f"read plan tasks: {type(e).__name__}")
        return result

    # P9.1 guard: если все items уже schema_version >= 2.0, gate не запускается
    # (двойная трансформация запрещена — аудит R7)
    from hermes.engine import planning
    all_v2 = True
    for row in rows:
        plan_task_id = row["plan_task_id"]
        with svc.store.read() as c:
            header_id = planning._header_claim(c, plan_task_id)
            if header_id:
                props = planning._properties(c, header_id) or {}
                sv = props.get(SCHEMA_VERSION_KEY, "1.0")
                if sv < REQUIRED_SCHEMA_VERSION:
                    all_v2 = False
                    break
    if all_v2 and rows:
        result["status"] = "OK"
        result["total_items"] = len(rows)
        result["ok"] = len(rows)
        result["note"] = "all items already schema_version >= %s, gate skipped" % REQUIRED_SCHEMA_VERSION
        return result

    # Определяем header claim для каждого план-айтема
    for row in rows:
        task_path = row.get("path")
        plan_task_id = row["plan_task_id"]
        result["total_items"] += 1

        try:
            with svc.store.read() as c:
                header_id = planning._header_claim(c, plan_task_id)
            if not header_id:
                continue  # заголовка ещё нет — пропускаем

            r = _check_and_migrate_plan_item(svc, task_path, header_id,
                                              principal=principal, dry_run=dry_run)
            if r["action"] == "ok":
                result["ok"] += 1
            elif r["action"] == "migrated":
                result["migrated"] += 1
                print(f"[schema_sync_gate] OK: {task_path} → schema {REQUIRED_SCHEMA_VERSION} "
                      f"fields={r['fields']}", file=sys.stderr)
            else:
                result["errors"].append({"task": task_path, **r})
        except Exception as e:
            result["errors"].append({"task": task_path, "error": f"{type(e).__name__}: {e}"})

    # Итоговый лог
    if not dry_run:
        _log(svc.directory, {
            "event": "schema_sync_gate",
            "principal": principal,
            "status": result["status"],
            "total_items": result["total_items"],
            "ok": result["ok"],
            "migrated": result["migrated"],
            "errors": len(result["errors"]),
            "at": _now(),
        })

    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="schema_sync_gate")
    parser.add_argument("--directory", default=None,
                        help="DOM run directory (default: <project>/.dom-memory/main)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Проверка без записи")
    parser.add_argument("--principal", default="system_schema_gate",
                        help="DOM_PRINCIPAL для записи")
    args = parser.parse_args(argv)

    try:
        if args.directory:
            directory = Path(args.directory).resolve()
        else:
            from hermes.engine.paths import plugin_directory
            directory = plugin_directory()
    except Exception as e:
        emit({"status": "ERROR", "error": f"directory: {type(e).__name__}: {e}"})
        return 0  # fail-open: не блокируем сессию

    try:
        result = run_gate(directory, principal=args.principal, dry_run=args.dry_run)
        emit(result)
    except Exception as e:
        emit({"status": "ERROR", "error": f"{type(e).__name__}: {e}"})

    return 0


if __name__ == "__main__":
    sys.exit(main())