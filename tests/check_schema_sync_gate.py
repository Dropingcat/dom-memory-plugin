"""Test Pre-flight Schema Sync Gate (П6.1).

Кейсы:
  A. База без CAP → gate обогащает → brief читает CAP
  B. База с CAP → gate ничего не меняет (idempotent)
  C. Нет плана → gate не падает
  D. dry-run не пишет
  E. _default_cap детерминирован

Self-contained: временная DOM-база, без сети, без user home.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "opencode"))

from scripts.schema_sync_gate import run_gate, REQUIRED_FIELDS_V2  # noqa: E402

PASS = 0
FAIL = 0


def _header_and_plan_task(svc):
    """Вспомогательная: получить header claim id и plan_task id из плана.
    
    Использует store.read() как контекстный менеджер с доступом к курсору.
    """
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
    # _header_claim ожидает курсор, не Store
    with svc.store.read() as c2:
        header = planning._header_claim(c2, row["plan_task_id"])
    return header, row


def test_a_migrates_v1_to_v2():
    """A: База без CAP → gate обогащает до v2."""
    global PASS, FAIL
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        project = Path(tmp)
        run = project / ".dom-memory" / "main"
        run.mkdir(parents=True, exist_ok=True)
        prev = os.environ.get("DOM_RUNTIME_ROOT")
        os.environ["DOM_RUNTIME_ROOT"] = str(project / ".dom-memory")
        try:
            from mockup.admission import Service
            from mockup import planning

            svc = Service(run, profile="lite", review_mode="auto")
            svc.start(request="Test SED migration")
            result = svc.plan_ingest(
                plan="1. Структура веток",
                contexts={"П1": "Тестирование schema_sync_gate"},
                source_revision="r1",
            )
            assert result.get("status") == "PLAN_INGESTED", str(result)

            header_id, row = _header_and_plan_task(svc)
            assert header_id is not None, "header claim должен существовать"

            with svc.store.read() as c:
                props = planning._properties(c, header_id) or {}
            missing = [f for f in REQUIRED_FIELDS_V2 if f not in props]
            assert len(missing) == len(REQUIRED_FIELDS_V2), \
                "в свежем плане не должно быть полей v2: missing=%s, props=%s" % (missing, list(props.keys()))

            # Запускаем gate
            gate_result = run_gate(svc.directory, dry_run=False)

            assert gate_result["status"] == "OK", "gate должен завершиться OK: %s" % gate_result
            assert gate_result["migrated"] >= 1, "gate должен обогатить минимум 1 айтем: %s" % gate_result

            # Проверяем: поля v2 появились
            with svc.store.read() as c:
                props2 = planning._properties(c, header_id) or {}
            for field in REQUIRED_FIELDS_V2:
                assert field in props2, "поле %s должно появиться после gate, есть: %s" % (field, list(props2.keys()))

            PASS += 1
            print("  [PASS] test_a: gate обогатил v1 до v2")
        finally:
            if prev is None:
                os.environ.pop("DOM_RUNTIME_ROOT", None)
            else:
                os.environ["DOM_RUNTIME_ROOT"] = prev


def test_b_idempotent():
    """B: База уже v2 → gate ничего не меняет."""
    global PASS, FAIL
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        project = Path(tmp)
        run = project / ".dom-memory" / "main"
        run.mkdir(parents=True, exist_ok=True)
        prev = os.environ.get("DOM_RUNTIME_ROOT")
        os.environ["DOM_RUNTIME_ROOT"] = str(project / ".dom-memory")
        try:
            from mockup.admission import Service
            from mockup import planning

            svc = Service(run, profile="lite", review_mode="auto")
            svc.start(request="Test idempotent")
            result = svc.plan_ingest(
                plan="1. Тест идемпотентности",
                source_revision="r1",
            )
            assert result.get("status") == "PLAN_INGESTED", str(result)

            header_id, _ = _header_and_plan_task(svc)
            assert header_id is not None

            # Вручную ставим schema_version=2.0 и все поля v2
            svc.annotate(header_id, kind="property", name="schema_version", value="2.0")
            svc.annotate(header_id, kind="property", name="CAP", value="test,manual")
            svc.annotate(header_id, kind="property", name="variants", value="[]")
            svc.annotate(header_id, kind="property", name="diff", value="N/A")
            svc.annotate(header_id, kind="property", name="card_coverage", value="0.0")

            # Запускаем gate
            result = run_gate(svc.directory, dry_run=False)
            assert result["status"] == "OK", "gate должен быть OK: %s" % result
            assert result["migrated"] == 0, \
                "gate не должен мигрировать уже v2: %s" % result

            PASS += 1
            print("  [PASS] test_b: gate идемпотентен")
        finally:
            if prev is None:
                os.environ.pop("DOM_RUNTIME_ROOT", None)
            else:
                os.environ["DOM_RUNTIME_ROOT"] = prev


def test_c_no_plan():
    """C: Нет плана → gate не падает."""
    global PASS, FAIL
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        project = Path(tmp)
        run = project / ".dom-memory" / "main"
        run.mkdir(parents=True, exist_ok=True)
        prev = os.environ.get("DOM_RUNTIME_ROOT")
        os.environ["DOM_RUNTIME_ROOT"] = str(project / ".dom-memory")
        try:
            from mockup.admission import Service
            svc = Service(run, profile="lite", review_mode="auto")
            svc.start(request="Test no plan")

            result = run_gate(svc.directory, dry_run=False)
            assert result["status"] in ("NO_PLAN", "OK"), \
                "без плана gate должен быть NO_PLAN или OK: %s" % result

            PASS += 1
            print("  [PASS] test_c: gate без плана не падает")
        finally:
            if prev is None:
                os.environ.pop("DOM_RUNTIME_ROOT", None)
            else:
                os.environ["DOM_RUNTIME_ROOT"] = prev


def test_d_dry_run():
    """D: dry-run не пишет."""
    global PASS, FAIL
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        project = Path(tmp)
        run = project / ".dom-memory" / "main"
        run.mkdir(parents=True, exist_ok=True)
        prev = os.environ.get("DOM_RUNTIME_ROOT")
        os.environ["DOM_RUNTIME_ROOT"] = str(project / ".dom-memory")
        try:
            from mockup.admission import Service
            from mockup import planning

            svc = Service(run, profile="lite", review_mode="auto")
            svc.start(request="Test dry-run")
            result = svc.plan_ingest(
                plan="1. Сухая проверка",
                source_revision="r1",
            )
            assert result.get("status") == "PLAN_INGESTED", str(result)

            # Dry-run
            gate_result = run_gate(svc.directory, dry_run=True)
            assert gate_result["dry_run"] is True, "dry_run флаг должен быть True: %s" % gate_result
            assert gate_result["status"] == "OK", "dry-run должен быть OK: %s" % gate_result

            # Проверяем, что schema_version не записана
            header_id, _ = _header_and_plan_task(svc)
            if header_id:
                with svc.store.read() as c:
                    props = planning._properties(c, header_id) or {}
                schema_ver = props.get("schema_version")
                # В dry-run может быть "1.0" (дефолт) но не "2.0"
                assert schema_ver is None or schema_ver in ("", "1.0"), \
                    "dry-run не должен писать schema_version: %s" % schema_ver

            PASS += 1
            print("  [PASS] test_d: dry-run не пишет")
        finally:
            if prev is None:
                os.environ.pop("DOM_RUNTIME_ROOT", None)
            else:
                os.environ["DOM_RUNTIME_ROOT"] = prev


def test_e_default_cap():
    """E: _default_cap детерминирован."""
    global PASS, FAIL
    from scripts.schema_sync_gate import _default_cap

    cap1 = _default_cap("П1", "Структура веток")
    cap2 = _default_cap("П1", "Структура веток")
    assert cap1 == cap2, "default_cap должен быть детерминирован: %s != %s" % (cap1, cap2)

    cap3 = _default_cap("П6.1", "Pre-flight Schema Sync Gate")
    assert len(cap3) > 0, "default_cap не должен быть пустым: %s" % cap3

    PASS += 1
    print("  [PASS] test_e: default_cap детерминирован")


if __name__ == "__main__":
    print("Schema Sync Gate tests (П6.1):")
    test_e_default_cap()
    test_c_no_plan()
    test_d_dry_run()
    test_a_migrates_v1_to_v2()
    test_b_idempotent()

    total = PASS + FAIL
    print("\n%d passed, %d failed (%d total)" % (PASS, FAIL, total))
    sys.exit(0 if FAIL == 0 else 1)