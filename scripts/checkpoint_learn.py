#!/usr/bin/env python3
"""scripts/checkpoint_learn.py — closed loop обучение на метриках checkpoint.

Запускает collector, читает efficiency-metrics, считает корреляции,
выдаёт рекомендации по частоте checkpoint.

Цикл:
    watcher.log → collector аггрегирует → efficiency-metrics обогащается
    → learn анализирует → рекомендация в лог → настройка частоты checkpoint

Запуск:
    python scripts/checkpoint_learn.py [--dir <dom-run-dir>] [--metrics <path>]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

from checkpoint_collector import collect_checkpoints, compute_metrics


def load_efficiency(metrics_path: Optional[Path]) -> dict:
    """Загружает efficiency-metrics.json."""
    if not metrics_path or not metrics_path.exists():
        return {}
    try:
        return json.loads(metrics_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def compute_learning(entries: list[dict],
                     efficiency: dict) -> dict:
    """
    Считает корреляцию между checkpoint метриками и user_clarifications.
    
    Возвращает:
        checkpoint_count     — сколько checkpoint'ов создано
        avg_clarifications   — среднее число уточнений на item
        trend                — rising | falling | stable (если >1 checkpoint)
        recommendation       — текстовая рекомендация
        next_action          — что делать
    """
    cp_metrics = compute_metrics(entries)
    cp_count = cp_metrics["total_checkpoints"]
    
    summary = efficiency.get("summary", {})
    total_items = summary.get("total_items", 0)
    total_clar = summary.get("total_clarifications", 0)
    avg_clar = summary.get("avg_clarifications_per_item", 0)
    
    rec = ""
    action = ""
    
    if cp_count == 0:
        rec = "Checkpoint'ы не созданы — ни одного ingest с checkpoint"
        action = "Проверить plan_hook.py: вызывается ли checkpoint_create() после plan_ingest"
    elif cp_metrics.get("queued_ratio", 0) > 0.6:
        rec = "Планы часто не записываются — конфликты ревизий"
        action = "Проверить base_revision: агент не читает текущий план перед записью"
    elif avg_clar > 2.0 and cp_count < 5:
        rec = "Слишком много уточнений — не хватает checkpoint'ов"
        action = "Увеличить частоту checkpoint'ов: создать checkpoint ДО plan_ingest (на каждую попытку)"
    elif avg_clar < 1.0 and cp_count > 10:
        rec = "Checkpoint'ов избыточно — качество плана хорошее"
        action = "Сократить частоту: checkpoint только на INGESTED, не на UNCHANGED"
    elif cp_metrics.get("warnings"):
        rec = "Технические проблемы: " + "; ".join(cp_metrics["warnings"])
        action = "Проверить latency и success rate в watcher.log"
    else:
        rec = "Метрики в норме"
        action = "Продолжать наблюдение"
    
    # Тренд (если есть история)
    items = efficiency.get("items", [])
    clar_history = [i.get("user_clarifications", 0) for i in items if i.get("user_clarifications") is not None]
    trend = "stable"
    if len(clar_history) >= 2:
        if clar_history[-1] < clar_history[0]:
            trend = "falling"
        elif clar_history[-1] > clar_history[0]:
            trend = "rising"
    
    return {
        "checkpoint_count": cp_count,
        "checkpoint_success_rate": cp_metrics["success_rate"],
        "checkpoint_avg_latency_ms": cp_metrics["avg_latency_ms"],
        "avg_clarifications": avg_clar,
        "total_items": total_items,
        "total_clarifications": total_clar,
        "trend": trend,
        "recommendation": rec,
        "next_action": action,
    }


def recommend_clarification_threshold(learning: dict) -> dict:
    """
    Предлагает пороги для метрики user_clarifications на основе checkpoint coverage.
    
    Если checkpoint_count >= total_items * 0.8 — coverage хороший,
    порог можно ужесточить (2.0 → 1.5).
    """
    total = learning["total_items"]
    cp_count = learning["checkpoint_count"]
    avg_clar = learning["avg_clarifications"]
    
    coverage_ratio = cp_count / max(total, 1)
    
    new_threshold = None
    if coverage_ratio >= 0.8 and avg_clar <= 1.5:
        new_threshold = 1.5  # ужесточить
    elif coverage_ratio < 0.5:
        new_threshold = 3.0  # ослабить (мало данных)
    
    return {
        "current_threshold": 2.0,
        "proposed_threshold": new_threshold,
        "coverage_ratio": round(coverage_ratio, 2),
        "reason": f"avg_clar={avg_clar}, coverage={coverage_ratio:.0%}"
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    
    p = argparse.ArgumentParser(description="Checkpoint closed loop learning")
    p.add_argument("--dir", type=Path, default=None,
                   help="DOM run directory")
    p.add_argument("--metrics", type=Path, default=None,
                   help="efficiency-metrics.json path")
    args = p.parse_args(argv)
    
    # Определяем директорию
    if args.dir:
        log_dir = args.dir
    else:
        log_dir = Path.cwd() / ".dom-memory" / "main"
    
    # Определяем metrics path
    metrics_path = args.metrics or (Path.cwd() / "docs" / "metrics" / "efficiency-metrics.json")
    
    # Загружаем данные
    log_path = log_dir / "watcher.log"
    entries = collect_checkpoints(log_path)
    efficiency = load_efficiency(metrics_path)
    
    # Считаем обучение
    learning = compute_learning(entries, efficiency)
    threshold_rec = recommend_clarification_threshold(learning)
    
    # Вывод
    print("=" * 60)
    print("CHECKPOINT LEARNING REPORT")
    print("=" * 60)
    print(f"  Checkpoints:          {learning['checkpoint_count']}")
    print(f"  Success rate:         {learning['checkpoint_success_rate']:.1%}")
    print(f"  Avg latency:          {learning['checkpoint_avg_latency_ms']}ms")
    print(f"  Total items:          {learning['total_items']}")
    print(f"  Avg clarifications:   {learning['avg_clarifications']}")
    print(f"  Trend:                {learning['trend']}")
    print(f"  Recommendation:       {learning['recommendation']}")
    print(f"  Next action:          {learning['next_action']}")
    print()
    
    if threshold_rec.get("proposed_threshold"):
        print(f"  Порог clarifications: {threshold_rec['current_threshold']} → {threshold_rec['proposed_threshold']}")
        print(f"    Reason: {threshold_rec['reason']}")
    else:
        print(f"  Порог clarifications: {threshold_rec['current_threshold']} (без изменений)")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())