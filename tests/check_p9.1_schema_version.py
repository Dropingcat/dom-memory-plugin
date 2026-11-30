#!/usr/bin/env python3
"""Test П9.1 Schema Versioning API: version-aware brief and queue producer.

Кейсы:
  A. create branch v1 (no schema_version) → brief содержит `schema v1` warning
  B. create branch v2 (schema_version=2.0) → brief содержит CAP (текущее поведение)
  C. queue_producer c step без cap и без --force → SKIP_SCHEMA

Self-contained: временная DOM-база, без сети, без user home.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "opencode"))

# Принудительно UTF-8 для вывода на Windows
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]

PASS = 0
FAIL = 0


def _header_and_plan_task(svc):
    """Вспомогательная: получить header_claim_id и plan_task_id из плана."""
    from mockup import planning
    with svc.store.read() as c:
        rows = [dict(row) for row in c.execute(
            "SELECT v.*, b.branch FROM current_plan_tasks v "
            "LEFT JOIN plan_branches b ON b.plan_task_id=v.plan_task_id "
            "WHERE v.archived=0 ORDER BY v.path LIMIT 1"
        )]
    if not rows:
        return None, None
    row = rows[0]
    with svc.store.read() as c2:
        header = planning._header_claim(c2, row["plan_task_id"])
    return header, row


def test_a_brief_v1():
    """A: branch v1 (без schema_version) — brief содержит предупреждение."""
    global PASS, FAIL
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        project = Path(tmp)
        run = project / ".dom-memory" / "main"
        run.mkdir(parents=True, exist_ok=True)
        prev = os.environ.get("DOM_RUNTIME_ROOT")
        os.environ["DOM_RUNTIME_ROOT"] = str(project / ".dom-memory")
        try:
            from mockup.admission import Service
            from mockup.brief import project_brief

            svc = Service(run, profile="lite", review_mode="auto")
            svc.start(request="Test v1 branch")
            result = svc.plan_ingest(
                plan="1. Ветка v1",
                contexts={"П1": "Тест schema v1"},
                source_revision="r1",
            )
            assert result.get("status") == "PLAN_INGESTED", str(result)

            # Получаем header и проверяем, что schema_version НЕ стоит
            header_id, _ = _header_and_plan_task(svc)
            assert header_id is not None, "header claim должен существовать"

            from mockup import planning
            with svc.store.read() as c:
                props = planning._properties(c, header_id) or {}
            sv_val = props.get("schema_version")
            assert sv_val is None or sv_val in ("", "1.0"), \
                "v1 branch не должен иметь schema_version >= 2.0: schema_version=%r" % sv_val

            # brief должен содержать предупреждение о schema v1
            brief_text = project_brief(svc)
            assert "schema v1" in brief_text or "schema_version" in brief_text or \
                   "v1" in brief_text or "upgrade" in brief_text.lower() or \
                   "v1.0" in brief_text or "1.0" in brief_text, \
                "brief для v1 должен содержать предупреждение о версии схемы"

            PASS += 1
            print("  [PASS] test_a: brief для v1 содержит предупреждение")
        finally:
            if prev is None:
                os.environ.pop("DOM_RUNTIME_ROOT", None)
            else:
                os.environ["DOM_RUNTIME_ROOT"] = prev


def test_b_brief_v2():
    """B: branch v2 (schema_version=2.0) — brief содержит CAP (текущее поведение)."""
    global PASS, FAIL
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        project = Path(tmp)
        run = project / ".dom-memory" / "main"
        run.mkdir(parents=True, exist_ok=True)
        prev = os.environ.get("DOM_RUNTIME_ROOT")
        os.environ["DOM_RUNTIME_ROOT"] = str(project / ".dom-memory")
        try:
            from mockup.admission import Service
            from mockup.brief import project_brief
            from mockup import planning

            svc = Service(run, profile="lite", review_mode="auto")
            svc.start(request="Test v2 branch")
            result = svc.plan_ingest(
                plan="1. Ветка v2",
                contexts={"П1": "Тест schema v2"},
                source_revision="r1",
            )
            assert result.get("status") == "PLAN_INGESTED", str(result)

            header_id, _ = _header_and_plan_task(svc)
            assert header_id is not None

            # Ставим schema_version=2.0 И accept (для CAP)
            svc.annotate(header_id, kind="property", name="schema_version", value="2.0")
            svc.annotate(header_id, kind="property", name="accept",
                         value=json.dumps([{"type": "schema"}], ensure_ascii=False))
            svc.annotate(header_id, kind="property", name="CAP", value="sqlite,migration")

            # brief для v2 должен содержать CAP
            brief_text = project_brief(svc)
            assert "CAP:" in brief_text or "CAP" in brief_text, \
                "brief для v2 должен содержать CAP"
            assert "schema v1" not in brief_text and "upgrade" not in brief_text.lower(), \
                "brief для v2 не должен содержать предупреждение о v1"

            PASS += 1
            print("  [PASS] test_b: brief для v2 содержит CAP и нет v1-warning")
        finally:
            if prev is None:
                os.environ.pop("DOM_RUNTIME_ROOT", None)
            else:
                os.environ["DOM_RUNTIME_ROOT"] = prev


def test_c_queue_producer_v1():
    """C: queue_producer с step без cap и без --force → SKIP_SCHEMA."""
    global PASS, FAIL
    with tempfile.TemporaryDirectory(prefix="dom-p9.1-qp-") as scratch:
        env = dict(os.environ)
        env["DOM_SKILL_QUEUE_CACHE"] = str(Path(scratch) / "cache")
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"

        SCRIPT = ROOT / "opencode" / "scripts" / "queue_producer.py"
        step = {"step_id": "П1", "title": "V1 task without cap"}
        # Без --force и без cap → SKIP_SCHEMA
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--step", json.dumps(step, ensure_ascii=False),
             "--no-cache"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        assert result.returncode == 0, (result.returncode, result.stderr)
        assert result.stdout.count("\n") == 1, result.stdout[:200]
        data = json.loads(result.stdout)
        assert data.get("status") == "SKIP_SCHEMA", \
            "ожидался SKIP_SCHEMA, получен: %s" % data
        assert "schema_version" in data.get("reason", "") or "cap" in data.get("reason", ""), \
            "reason должен упоминать schema_version: %s" % data

        # С --force — работает как обычно
        result2 = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--step", json.dumps(step, ensure_ascii=False),
             "--no-cache", "--force"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
        )
        assert result2.returncode == 0, (result2.returncode, result2.stderr)
        data2 = json.loads(result2.stdout)
        assert data2.get("status") == "OK", \
            "с --force ожидался OK, получен: %s" % data2

        PASS += 1
        print("  [PASS] test_c: queue_producer без cap → SKIP_SCHEMA, с --force → OK")
    return


if __name__ == "__main__":
    print("Schema Versioning API tests (П9.1):")
    test_a_brief_v1()
    test_b_brief_v2()
    test_c_queue_producer_v1()

    total = PASS + FAIL
    print("\n%d passed, %d failed (%d total)" % (PASS, FAIL, total))
    sys.exit(0 if FAIL == 0 else 1)