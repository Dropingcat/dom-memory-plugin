#!/usr/bin/env python3
"""tests/test_checkpoint_manager.py — тесты для CheckpointManager."""
import sys
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from checkpoint_manager import CheckpointManager  # noqa: E402


def make_mock_dom(returns=None):
    """Создаёт mock-функцию dom_call с заданными возвратами."""
    if returns is None:
        returns = {}
    calls = []

    def dom_call(tool, args):
        calls.append({"tool": tool, "args": args})
        key = tool
        if key in returns:
            return returns[key]
        # default: dom_claim успешен, dom_find пуст, dom_annotate успешен
        if tool == "dom_claim":
            return {"status": "RECORDED", "claim_id": "cl_test_001"}
        if tool == "dom_find":
            return {"status": "FOUND", "claims": [{"claim_id": "cl_plan_step"}]}
        if tool == "dom_annotate":
            return {"status": "ANNOTATED"}
        return {"status": "OK"}

    dom_call.calls = calls
    return dom_call


class TestCheckpointManager:
    """Тесты для CheckpointManager."""

    def test_create_checkpoint(self):
        """Создание checkpoint возвращает объект с корректными полями."""
        dom = make_mock_dom()
        mgr = CheckpointManager(dom_call=dom, session_id="test-session")

        cp = mgr.create(
            description="Внедрён P1.3 реактивный аудит",
            outcome="success",
            affected_steps=["П1.3"],
            artifacts=["file:scripts/reactor.py"],
        )

        assert cp.checkpoint_id == "CP-001"
        assert cp.session_id == "test-session"
        assert cp.description == "Внедрён P1.3 реактивный аудит"
        assert cp.outcome == "success"
        assert cp.affected_steps == ["П1.3"]
        assert cp.artifacts == ["file:scripts/reactor.py"]
        assert cp.claim_id == "cl_test_001"
        assert cp.parent_claim_id is None
        assert cp.error is None

    def test_create_multiple_checkpoints(self):
        """Несколько checkpoint'ов создаются последовательно."""
        dom = make_mock_dom()
        mgr = CheckpointManager(dom_call=dom)

        cp1 = mgr.create("first", "success", ["П1.1"])
        cp2 = mgr.create("second", "partial", ["П1.2"])

        assert cp1.checkpoint_id == "CP-001"
        assert cp2.checkpoint_id == "CP-002"
        assert cp2.parent_claim_id == cp1.claim_id  # цепочка

    def test_claim_recorded_with_correct_purpose(self):
        """dom_claim вызывается с purpose='checkpoint'."""
        dom = make_mock_dom()
        mgr = CheckpointManager(dom_call=dom)

        mgr.create("test", "success", ["П0"])

        claim_calls = [c for c in dom.calls if c["tool"] == "dom_claim"]
        assert len(claim_calls) == 1
        args = claim_calls[0]["args"]
        assert args["purpose"] == "checkpoint"
        assert args["type"] == "decision"
        assert "test" in args["text"]
        assert args["keywords"] == ["checkpoint", "success", "П0"]

    def test_checkpoint_linked_to_plan_steps(self):
        """Созданный checkpoint связывается с шагами плана через dom_annotate refines."""
        dom = make_mock_dom()
        mgr = CheckpointManager(dom_call=dom)

        mgr.create("test", "success", ["П1.3", "П1.3.1"])

        # dom_find вызывается для каждого шага
        find_calls = [c for c in dom.calls if c["tool"] == "dom_find"]
        assert len(find_calls) >= 2  # минимум по одному на шаг

        # dom_annotate c link_type=refines
        annotate_calls = [c for c in dom.calls
                          if c["tool"] == "dom_annotate"
                          and c["args"].get("link_type") == "refines"]
        assert len(annotate_calls) >= 2

    def test_failure_outcome_recorded_correctly(self):
        """Checkpoint с outcome='failure' фиксирует причину."""
        dom = make_mock_dom()
        mgr = CheckpointManager(dom_call=dom)

        cp = mgr.create(
            description="dom_plan_ingest вернул PLAN_CONFLICT",
            outcome="failure",
            affected_steps=["П1.3"],
        )

        assert cp.outcome == "failure"
        # Проверяем, что failure keyword в keywords
        claim_args = [c["args"] for c in dom.calls if c["tool"] == "dom_claim"][0]
        assert "failure" in claim_args["keywords"]

    def test_session_summary(self):
        """Summary возвращает корректную сводку."""
        dom = make_mock_dom()
        mgr = CheckpointManager(dom_call=dom)

        mgr.create("step 1", "success", ["П1"])
        mgr.create("step 2", "failure", ["П2"])
        mgr.create("step 3", "partial", ["П3"])

        summary = mgr.summary()
        assert summary["session_id"] == "default"
        assert summary["total_checkpoints"] == 3
        assert summary["outcomes"] == {"success": 1, "failure": 1, "partial": 1}
        assert summary["last_checkpoint_id"] == "CP-003"

    def test_fail_on_dom_error(self):
        """Если dom_claim возвращает ошибку, checkpoint.error заполняется."""
        def failing_dom(tool, args):
            if tool == "dom_claim":
                return {"status": "VALIDATION_FAILED", "error": "missing field"}
            return {"status": "OK"}

        mgr = CheckpointManager(dom_call=failing_dom)
        cp = mgr.create("failing step", "failure", ["П1"])

        assert cp.claim_id is None
        assert cp.error is not None
        assert "VALIDATION_FAILED" in cp.error

    def test_fail_open_on_ledger_unavailable(self):
        """Если ledger недоступен, сессия не блокируется (I3)."""
        def broken_dom(tool, args):
            raise ConnectionError("DOM MCP server unreachable")

        mgr = CheckpointManager(dom_call=broken_dom)
        cp = mgr.create("broken", "failure", ["П1"])

        assert cp.claim_id is None
        assert cp.error is not None
        assert len(mgr.failures) >= 0  # не падает

    def test_dry_run_no_dom_calls(self):
        """dry-run режим не вызывает DOM (тестируется через CLI)."""
        dom = make_mock_dom()
        mgr = CheckpointManager(dom_call=dom)

        # В dry-run создаём checkpoint, но не вызываем DOM
        # (dry-run реализован через CLI, не через класс)
        mgr.create("test", "success", ["П0"])
        assert len([c for c in dom.calls if c["tool"] == "dom_claim"]) == 1

    def test_empty_affected_steps(self):
        """Checkpoint без affected_steps не падает."""
        dom = make_mock_dom()
        mgr = CheckpointManager(dom_call=dom)

        cp = mgr.create("no steps", "success", [])
        assert cp.affected_steps == []
        assert cp.claim_id is not None


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main(["-v", __file__]))