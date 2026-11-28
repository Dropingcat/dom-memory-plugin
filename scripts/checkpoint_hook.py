#!/usr/bin/env python3
"""scripts/checkpoint_hook.py — серверная часть checkpoint (native, без MCP).

Вызывается из plan_hook.py после успешного plan_ingest.
Пишет checkpoint напрямую через svc.claim() — без MCP, без JSON, без simulated mode.

Измеримые параметры (см. docs/architecture/ARCHITECTURE_CHAIN.md §v0.3.2):
  checkpoint_latency_ms  — время записи checkpoint (цель < 50ms)
  checkpoint_success     — True/False
  checkpoint_claim_size  — размер текста клайма (цель < 500 bytes)

Инварианты:
  I1 fail-open: ошибка checkpoint не откатывает ingest
  I2 idempotency: один revision → один checkpoint
  I3 latency < 200ms: иначе async
"""
from __future__ import annotations

import json
import time
from typing import Any, Optional


def checkpoint_create(svc: Any,
                      session: Optional[str],
                      principal: Optional[str],
                      revision: str,
                      outcome: str,
                      task_count: int,
                      directory,
                      extra: Optional[dict] = None) -> Optional[str]:
    """
    Создаёт checkpoint в DOM ledger напрямую через svc.claim().

    Параметры:
        svc        — Service object (из plan_hook)
        session    — ID сессии (DOM_SESSION)
        principal  — автор (DOM_PRINCIPAL)
        revision   — source_revision после plan_ingest
        outcome    — "ingested" | "unchanged" | "queued" | "queued_conflict" | "queued_stale"
        task_count — количество задач в плане
        directory  — DOM run directory (для логирования)
        extra      — дополнительные данные (job, reason, conflict details)

    Возвращает claim_id или None (fail-open).
    """
    t0 = time.monotonic()
    claim_id = None
    try:
        # I2: idempotency — revision уникален
        if extra:
            # Queued states: нет revision, есть причина
            reason = extra.get("reason") or extra.get("job") or ""
            text = f"[CP] {outcome}: {reason}"
            keywords = ["checkpoint", outcome] + [extra.get("job", ""), extra.get("reason", "")]
        else:
            text = f"[CP] revision {revision}: {task_count} tasks [{outcome}]"
            keywords = ["checkpoint", outcome, revision]
        
        result = svc.claim(
            branch="AA",
            type="decision",
            text=text,
            purpose="checkpoint",
            session=session or "",
            principal=principal or "",
            keywords=[k for k in keywords if k],
        )
        claim_id = result.get("claim_id")
        status_code = result.get("status", "UNKNOWN")
        
    except Exception as exc:
        status_code = f"FAIL_{type(exc).__name__}"
        claim_id = None

    latency_ms = round((time.monotonic() - t0) * 1000, 1)
    
    # Лог одной строкой (machine-readable)
    log_entry = {
        "event": "checkpoint",
        "claim_id": claim_id or "null",
        "revision": revision,
        "session": session or "",
        "latency_ms": latency_ms,
        "outcome": outcome,
        "task_count": task_count,
        "status": status_code,
    }
    if extra:
        log_entry["extra"] = extra
    log_entry = json.dumps(log_entry)
    
    # Пишем в watcher.log
    try:
        log_path = directory / "watcher.log"
        with log_path.open("a", encoding="utf-8") as f:
            f.write(log_entry + "\n")
    except Exception:
        pass  # fail-open: даже лог не должен ломать checkpoint
    
    # I3: предупреждение при высокой latency
    if latency_ms > 200:
        import sys
        print(f"checkpoint: HIGH LATENCY {latency_ms}ms — revision {revision}", file=sys.stderr)
    
    return claim_id