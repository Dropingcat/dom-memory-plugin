#!/usr/bin/env python3
"""scripts/checkpoint_manager.py — менеджер контрольных точек сессии.

Создаёт клаймы с purpose="checkpoint" в DOM ledger после каждого
значимого события: закрытие шага плана, ошибка, промежуточный результат.

Инварианты:
  I1 обязательность: каждый checkpoint создаёт клайм в ledger
  I2 связность: каждый клайм связан с планом через basis
  I3 fail-open: если ledger недоступен, сессия не блокируется

Зависимости: stdlib Python 3.11+. DOM MCP инструменты через функцию dom_call.

Пример:
    manager = CheckpointManager(dom_call=my_dom_function)
    cp = manager.create(description="Внедрён P1.3 реактивный аудит",
                         outcome="success",
                         affected_steps=["П1.3"],
                         artifacts=["file:opencode/hooks/plan_hook.py"])
    # cp.claim_id — ID клайма в ledger
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Literal, Optional


# --------------------------------------------------------------------------- #
# 1. Структуры
# --------------------------------------------------------------------------- #
@dataclass
class Checkpoint:
    """Одна контрольная точка сессии."""
    checkpoint_id: str
    session_id: str
    timestamp: str
    description: str
    outcome: Literal["success", "partial", "failure", "blocked"]
    affected_steps: list[str]
    artifacts: list[str] = field(default_factory=list)
    claim_id: Optional[str] = None
    parent_claim_id: Optional[str] = None
    error: Optional[str] = None


# --------------------------------------------------------------------------- #
# 2. CheckpointManager
# --------------------------------------------------------------------------- #
class CheckpointManager:
    """Создаёт checkpoint с записью в DOM ledger."""

    def __init__(self, dom_call: Callable, session_id: str = "default"):
        """
        dom_call: функция, вызывающая DOM MCP инструменты.
                  Сигнатура: dom_call(tool_name: str, args: dict) -> dict
                  Пример: lambda tool, args: my_mcp_adapter.call(tool, args)
        session_id: идентификатор сессии
        """
        self.dom = dom_call
        self.session_id = session_id
        self._checkpoints: list[Checkpoint] = []
        self._failures: list[str] = []

    @property
    def checkpoints(self) -> list[Checkpoint]:
        return list(self._checkpoints)

    @property
    def failures(self) -> list[str]:
        return list(self._failures)

    def create(self, description: str, outcome: str,
               affected_steps: list[str],
               artifacts: list[str] | None = None,
               plan_task: str | None = None) -> Checkpoint:
        """
        Создаёт checkpoint: записывает клайм в DOM, связывает с планом.

        Параметры:
            description:   что было сделано
            outcome:       success | partial | failure | blocked
            affected_steps: какие шаги плана затронуты (напр. ["П1.3", "П1.3.1"])
            artifacts:     ссылки на артефакты (напр. ["claim:AA100", "file:script.py"])
            plan_task:     задача плана для dom_claim (по умолчанию первый affected_step)

        Возвращает Checkpoint с claim_id (если запись успешна) или error.
        """
        cp_id = f"CP-{len(self._checkpoints) + 1:03d}"
        ts = datetime.now(timezone.utc).isoformat()
        parent_id = self._checkpoints[-1].claim_id if self._checkpoints else None
        first_step = plan_task or (affected_steps[0] if affected_steps else "П0")

        cp = Checkpoint(
            checkpoint_id=cp_id,
            session_id=self.session_id,
            timestamp=ts,
            description=description,
            outcome=outcome,
            affected_steps=list(affected_steps),
            artifacts=list(artifacts or []),
            parent_claim_id=parent_id,
        )

        # I1: запись в ledger
        try:
            result = self.dom("dom_claim", {
                "plan_task": first_step,
                "type": "decision",
                "text": f"[{cp_id}] {description}",
                "rationale": f"outcome={outcome}, steps={','.join(affected_steps)}",
                "purpose": "checkpoint",
                "keywords": ["checkpoint", outcome] + affected_steps,
                "basis": [parent_id] if parent_id else [],
            })
            status = result.get("status", "")
            if status == "RECORDED":
                cp.claim_id = result.get("claim_id")
            else:
                cp.error = f"dom_claim status={status}"
        except Exception as exc:
            cp.error = f"{type(exc).__name__}: {exc}"

        # I2: связь через refines (только если claim записан)
        if cp.claim_id:
            for step in affected_steps:
                try:
                    # Ищем claim шага плана через dom_find
                    step_result = self.dom("dom_find", {
                        "keywords": [step],
                        "current_only": True,
                        "limit": 1,
                    })
                    # dom_find возвращает {"status":"FOUND","claims":[...]}
                    step_claims = step_result.get("claims") or []
                    if step_claims and step_claims[0].get("claim_id"):
                        self.dom("dom_annotate", {
                            "claim_id": cp.claim_id,
                            "kind": "link",
                            "link_type": "refines",
                            "target_claim_id": step_claims[0]["claim_id"],
                        })
                except Exception as exc:
                    self._failures.append(f"link {step}: {exc}")

        self._checkpoints.append(cp)
        return cp

    def summary(self) -> dict:
        """Сводка по checkpoints за сессию."""
        total = len(self._checkpoints)
        outcomes = {}
        for cp in self._checkpoints:
            outcomes[cp.outcome] = outcomes.get(cp.outcome, 0) + 1
        return {
            "session_id": self.session_id,
            "total_checkpoints": total,
            "outcomes": outcomes,
            "failures": len(self._failures),
            "last_checkpoint_id": self._checkpoints[-1].checkpoint_id if self._checkpoints else None,
        }


# --------------------------------------------------------------------------- #
# 3. Wrapper для прямого использования
# --------------------------------------------------------------------------- #
class DomCallWrapper:
    """Адаптер, который вызывает DOM MCP через переданную функцию.

    Используется для инъекции без зависимости от конкретного MCP-клиента.
    """

    def __init__(self, call_fn: Callable):
        self._fn = call_fn

    def __call__(self, tool: str, args: dict) -> dict:
        return self._fn(tool, args)


# --------------------------------------------------------------------------- #
# 4. CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    """CLI для тестирования: создаёт checkpoint в simulated DOM."""
    import argparse
    import sys

    p = argparse.ArgumentParser(description="Checkpoint Manager CLI")
    p.add_argument("description", help="Описание checkpoint")
    p.add_argument("--outcome", choices=["success", "partial", "failure", "blocked"],
                   default="success")
    p.add_argument("--steps", nargs="*", default=["П0"],
                   help="Затронутые шаги плана")
    p.add_argument("--session", default="cli-session",
                   help="ID сессии")
    p.add_argument("--dry-run", action="store_true",
                   help="Не вызывать DOM, только показать что будет записано")
    args = p.parse_args(argv)

    if args.dry_run:
        print(json.dumps({
            "checkpoint": {
                "description": args.description,
                "outcome": args.outcome,
                "steps": args.steps,
                "session": args.session,
            },
            "note": "dry-run: DOM не вызывался",
        }, ensure_ascii=False, indent=2))
        return 0

    print(f"checkpoint_manager: для реального вызова требуется dom_call функция.",
          file=sys.stderr)
    print(f"  description: {args.description}", file=sys.stderr)
    print(f"  outcome: {args.outcome}", file=sys.stderr)
    print(f"  steps: {args.steps}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())