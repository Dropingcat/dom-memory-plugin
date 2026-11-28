#!/usr/bin/env python3
"""scripts/checkpoint_collector.py — агрегация метрик checkpoint из watcher.log.

Читает watcher.log, выделяет JSON-строки с event="checkpoint",
считает статистику: latency, success_rate, session_coverage.

Запуск:
    python scripts/checkpoint_collector.py [--dir <dom-run-dir>] [--json]

Измеримые параметры (Фаза 2):
    total_checkpoints     — общее количество
    avg_latency_ms        — средняя задержка записи
    p95_latency_ms        — 95-й перцентиль
    success_rate          — доля успешных (claim_id != null)
    session_count         — уникальных сессий
    avg_tasks_per_checkpoint — среднее число задач
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Optional


def collect_checkpoints(log_path: Path) -> list[dict]:
    """Читает watcher.log, извлекает checkpoint-события."""
    if not log_path.exists():
        return []
    
    entries = []
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if obj.get("event") == "checkpoint":
                    entries.append(obj)
            except (json.JSONDecodeError, ValueError):
                pass
    except OSError:
        return []
    return entries


def compute_metrics(entries: list[dict]) -> dict:
    """Считает агрегированные метрики."""
    if not entries:
        return {
            "total_checkpoints": 0,
            "avg_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
            "success_rate": 0.0,
            "session_count": 0,
            "avg_tasks_per_checkpoint": 0.0,
            "outcomes": {},
            "warnings": [],
        }
    
    latencies = sorted(e.get("latency_ms", 0) for e in entries)
    successes = sum(1 for e in entries if e.get("claim_id") and e["claim_id"] != "null")
    sessions = set(e.get("session", "") for e in entries if e.get("session"))
    tasks = [e.get("task_count", 0) for e in entries if e.get("task_count") is not None]
    
    n = len(entries)
    avg_latency = sum(latencies) / n if n else 0.0
    p95_idx = min(n - 1, int(n * 0.95 + 0.5)) if n else 0  # round to nearest
    p95_idx = max(0, p95_idx)
    p95_latency = latencies[p95_idx] if latencies else 0.0
    success_rate = successes / n if n else 0.0
    avg_tasks = sum(tasks) / len(tasks) if tasks else 0.0
    
    # Распределение по outcome
    outcomes = defaultdict(int)
    for e in entries:
        outcomes[e.get("outcome", "unknown")] += 1
    
    # Предупреждения
    warnings = []
    if avg_latency > 100:
        warnings.append(f"HIGH_LATENCY: avg {avg_latency:.0f}ms > 100ms")
    if success_rate < 0.99:
        warnings.append(f"LOW_SUCCESS: {success_rate:.1%} < 99%")
    if sessions and len(entries) / len(sessions) < 2:
        warnings.append("LOW_COVERAGE: < 2 checkpoints per session avg")
    queued_ratio = sum(1 for e in entries if "queued" in e.get("outcome", "")) / n if n else 0.0
    if queued_ratio > 0.5:
        warnings.append(f"HIGH_QUEUED_RATIO: {queued_ratio:.0%} планов в очереди — проверьте base_revision")
    
    return {
        "total_checkpoints": n,
        "avg_latency_ms": round(avg_latency, 1),
        "p95_latency_ms": round(p95_latency, 1),
        "success_rate": round(success_rate, 4),
        "session_count": len(sessions),
        "avg_tasks_per_checkpoint": round(avg_tasks, 1),
        "outcomes": dict(outcomes),
        "queued_ratio": round(queued_ratio, 4),
        "warnings": warnings,
    }


def update_efficiency_metrics(metrics: dict, metrics_path: Path) -> None:
    """Дополняет efficiency-metrics.json данными из collector."""
    if not metrics_path.exists():
        return
    
    try:
        data = json.loads(metrics_path.read_text(encoding="utf-8"))
        data["checkpoint_metrics"] = {
            "total": metrics["total_checkpoints"],
            "avg_latency_ms": metrics["avg_latency_ms"],
            "p95_latency_ms": metrics["p95_latency_ms"],
            "success_rate": metrics["success_rate"],
            "warnings": metrics.get("warnings", []),
        }
        # Обновляем рекомендацию
        clar = data.get("summary", {}).get("avg_clarifications_per_item", 0)
        cp_count = metrics["total_checkpoints"]
        recs = data.get("recommendations") or []
        if clar > 2.0 and cp_count < 5:
            recs.append(
                "Увеличить частоту checkpoint'ов — avg_clarifications > 2.0"
            )
        elif clar < 1.0 and cp_count > 10:
            recs.append(
                "Checkpoint'ов избыточно — можно сократить (avg_clarifications < 1.0)"
            )
        if recs:
            data["recommendations"] = recs
        metrics_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8"
        )
    except (OSError, json.JSONDecodeError):
        pass


def main(argv: list[str] | None = None) -> int:
    import argparse
    
    p = argparse.ArgumentParser(description="Checkpoint metrics collector")
    p.add_argument("--dir", type=Path, default=None,
                   help="DOM run directory (default: auto-detect)")
    p.add_argument("--json", action="store_true", help="JSON output only")
    p.add_argument("--metrics", type=Path, default=None,
                   help="Update efficiency-metrics.json at this path")
    args = p.parse_args(argv)
    
    # Определяем директорию
    if args.dir:
        log_dir = args.dir
    else:
        # Авто-детект: project root /.dom-memory/main
        log_dir = Path.cwd() / ".dom-memory" / "main"
    
    log_path = log_dir / "watcher.log"
    entries = collect_checkpoints(log_path)
    metrics = compute_metrics(entries)
    
    # Обновляем efficiency-metrics.json если указан
    if args.metrics and metrics["total_checkpoints"] > 0:
        update_efficiency_metrics(metrics, args.metrics)
    
    if args.json:
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
    else:
        print(f"checkpoint_collector: {log_path}")
        print(f"  total_checkpoints:       {metrics['total_checkpoints']}")
        print(f"  avg_latency_ms:          {metrics['avg_latency_ms']}")
        print(f"  p95_latency_ms:          {metrics['p95_latency_ms']}")
        print(f"  success_rate:            {metrics['success_rate']:.1%}")
        print(f"  session_count:           {metrics['session_count']}")
        print(f"  avg_tasks_per_checkpoint: {metrics['avg_tasks_per_checkpoint']}")
        if metrics["outcomes"]:
            print(f"  outcomes:                {metrics['outcomes']}")
        if metrics["warnings"]:
            for w in metrics["warnings"]:
                print(f"  ⚠ {w}")
    
    return 0 if not metrics["warnings"] else 1


if __name__ == "__main__":
    sys.exit(main())