#!/usr/bin/env python3
"""scripts/grain_loop.py — замыкание learn → factory_run.

Анализирует метрики зёрен, генерирует блок для инъекции в промпт,
решает какую частоту инъекций использовать.

Выбор блока в промпте:
  system (постоянно)    — базовые правила grain extraction
  context (по шагам)    — текущие метрики и рекомендации
  post-gen (после ответа) — анализ качества извлечения

Частотность:
  threshold (событие)   — при превышении порога orphan_ratio > 0.5
  periodic (N шагов)    — каждые N=10 шагов сессии
  on_demand (ручной)    — только по запросу

Запуск:
  python scripts/grain_loop.py --metrics <collector-output>
  python scripts/grain_loop.py --mode analyze  # анализ сессии
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Optional

PromptBlock = Literal["system", "context", "post_gen"]
InjectionMode = Literal["threshold", "periodic", "on_demand"]


@dataclass
class LoopDecision:
    """Решение цикла: что инжектировать, куда, как часто."""
    inject_block: PromptBlock = "context"
    inject_text: str = ""
    mode: InjectionMode = "threshold"
    frequency_steps: int = 10
    triggered_by: str = ""
    priority: int = 0  # 0=info, 1=warn, 2=action_required


class GrainLoop:
    """Цикл очистки → формализации → проверки зёрен.

    Анализирует метрики и решает: что сказать агенту, куда, как часто.
    """

    def __init__(self, metrics: Optional[dict] = None):
        self.metrics = metrics or {}
        self._last_injection_step = 0
        self._trigger_count = 0

    @staticmethod
    def analyze(grain_metrics: dict, step_index: int = 0) -> list[LoopDecision]:
        """Анализ метрик, возвращает список решений о инъекциях."""
        decisions: list[LoopDecision] = []

        orphan = grain_metrics.get("orphan_ratio", 0)
        dup = grain_metrics.get("duplicate_rate", 0)
        depth = grain_metrics.get("fractal_max_depth", 0)
        count = grain_metrics.get("grain_count", 0)
        conn = grain_metrics.get("connection_count", 0)

        # Решение 1: HIGH_ORPHAN → inject в context, threshold mode
        if orphan > 0.5 and count >= 3:
            decisions.append(LoopDecision(
                inject_block="context",
                inject_text=(
                    f"[GRAIN] orphan_ratio={orphan:.0%} > 50%. "
                    f"{int(orphan * count)}/{count} grains без связей. "
                    f"Рекомендация: перелинковать зёрна вручную или "
                    f"запустить factory_run_queue с контрактом grain_relink."
                ),
                mode="threshold",
                triggered_by=f"orphan_ratio={orphan:.0%}",
                priority=2 if orphan > 0.7 else 1,
            ))

        # Решение 2: HIGH_DUPLICATE → inject в context, threshold mode
        if dup > 0.15 and count >= 3:
            decisions.append(LoopDecision(
                inject_block="context",
                inject_text=(
                    f"[GRAIN] duplicate_rate={dup:.0%} > 15%. "
                    f"Повторы снижают качество. "
                    f"Рекомендация: ужесточить fuzzy_threshold до 0.95."
                ),
                mode="threshold",
                triggered_by=f"duplicate_rate={dup:.0%}",
                priority=1,
            ))

        # Решение 3: Нормальные метрики → inject в system, periodic mode
        if count > 0 and not decisions:
            decisions.append(LoopDecision(
                inject_block="system",
                inject_text=(
                    f"[GRAIN] metrics OK. count={count} connections={conn} "
                    f"orphan={orphan:.0%} depth={depth}."
                ),
                mode="periodic",
                frequency_steps=10,
                triggered_by="periodic_check",
                priority=0,
            ))

        # Решение 4: Empty metrics → inject в system, on_demand mode
        if count == 0:
            decisions.append(LoopDecision(
                inject_block="system",
                inject_text=(
                    "[GRAIN] Нет зёрен. Активировать grain_extractor "
                    "при появлении нового текста."
                ),
                mode="on_demand",
                triggered_by="no_grains",
                priority=0,
            ))

        return decisions

    def should_inject(self, decision: LoopDecision,
                      step_index: int,
                      available_blocks: list[PromptBlock]) -> bool:
        """Проверяет, нужно ли инжектировать решение в промпт."""
        if decision.inject_block not in available_blocks:
            return False
        if decision.mode == "on_demand":
            return False  # только по запросу
        if decision.mode == "threshold":
            return True  # всегда при превышении
        if decision.mode == "periodic":
            if step_index - self._last_injection_step >= decision.frequency_steps:
                self._last_injection_step = step_index
                return True
        return False

    def format_for_prompt(self, decisions: list[LoopDecision],
                          available: list[PromptBlock]) -> dict[str, list[str]]:
        """Форматирует решения в блоки для инъекции в промпт.

        Возвращает {block: [text, ...]} для system/context/post_gen.
        """
        blocks: dict[str, list[str]] = {"system": [], "context": [], "post_gen": []}
        for d in decisions:
            if d.inject_block in available and d.inject_text:
                blocks[d.inject_block].append(d.inject_text)
        return blocks


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="Grain loop: learn -> factory_run")
    p.add_argument("--metrics", type=str, default=None,
                   help="JSON string with grain metrics")
    p.add_argument("--metrics-file", type=Path, default=None,
                   help="JSON file with grain metrics")
    p.add_argument("--step", type=int, default=0,
                   help="Current step index")
    p.add_argument("--mode", choices=["analyze", "inject", "both"],
                   default="analyze")
    p.add_argument("--blocks", nargs="*", default=["system", "context"],
                   help="Available prompt blocks")
    args = p.parse_args(argv)

    # Load metrics
    if args.metrics:
        metrics = json.loads(args.metrics)
    elif args.metrics_file and args.metrics_file.exists():
        metrics = json.loads(args.metrics_file.read_text(encoding="utf-8"))
    else:
        # Default test metrics
        metrics = {"grain_count": 5, "connection_count": 2,
                   "orphan_ratio": 0.6, "duplicate_rate": 0.1,
                   "fractal_max_depth": 1}

    loop = GrainLoop(metrics)
    decisions = loop.analyze(metrics, args.step)

    if args.mode in ("inject", "both"):
        blocks = loop.format_for_prompt(decisions, args.blocks)
        print(json.dumps({
            "metrics": metrics,
            "decisions": [
                {"block": d.inject_block, "mode": d.mode,
                 "priority": d.priority, "text": d.inject_text[:100]}
                for d in decisions
            ],
            "injection_blocks": blocks,
        }, ensure_ascii=False, indent=2))
    else:
        print(f"Grain metrics: count={metrics.get('grain_count')} "
              f"orphan={metrics.get('orphan_ratio',0):.0%} "
              f"dup={metrics.get('duplicate_rate',0):.0%}")
        print(f"Decisions: {len(decisions)}")
        for d in decisions:
            inject = "INJECT" if loop.should_inject(d, args.step, args.blocks) else "HOLD"
            print(f"  [{inject}] block={d.inject_block} mode={d.mode} "
                  f"priority={d.priority} — {d.inject_text[:80]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())