"""Tests for factory_server — 9 MCP tools, structured responses.

Run with: cd <project_root> && python -m pytest hermes/tests/test_factory_server.py -v
"""
import sys
from pathlib import Path

_PROJ = Path(__file__).resolve().parents[2]
if str(_PROJ) not in sys.path:
    sys.path.insert(0, str(_PROJ))

import json
import pytest
from hermes.scripts.factory_server import (
    factory_ctl, contract_validator, runner, state_reducer,
    provenance, planning_reactor, injection_block, skill_master, contract_capture
)


@pytest.mark.anyio
async def test_factory_ctl_status():
    result = await factory_ctl(action="status")
    data = json.loads(result)
    assert "pipeline" in data
    assert "config" in data


@pytest.mark.anyio
async def test_factory_ctl_start():
    result = await factory_ctl(action="start")
    data = json.loads(result)
    assert data.get("pipeline") == "started"
    assert "gate_policy" in data


@pytest.mark.anyio
async def test_factory_ctl_cancel():
    result = await factory_ctl(action="cancel")
    data = json.loads(result)
    assert data.get("pipeline") == "cancelled"


@pytest.mark.anyio
async def test_contract_validator_valid():
    contract = {"plan_task": "P1", "accept": ["dom-claim"], "context": "test"}
    result = await contract_validator(contract=contract)
    data = json.loads(result)
    assert data["valid"] is True
    assert data["contract_id"] == "P1"


@pytest.mark.anyio
async def test_contract_validator_invalid():
    contract = {"plan_task": "P2"}
    result = await contract_validator(contract=contract)
    data = json.loads(result)
    assert data["valid"] is False
    assert len(data["issues"]) >= 2  # missing accept and context


@pytest.mark.anyio
async def test_runner():
    result = await runner(step="A1", context={"input": "test"})
    data = json.loads(result)
    assert data["step"] == "A1"
    assert data["state"]["status"] == "completed"


@pytest.mark.anyio
async def test_state_reducer():
    results = [{"step": "A1"}, {"step": "A2"}]
    result = await state_reducer(results=results)
    data = json.loads(result)
    assert data["steps_completed"] == 2
    assert data["status"] == "reduced"


@pytest.mark.anyio
async def test_provenance():
    result = await provenance(decision_id="dec-1", steps=[{"step": "A1", "action": "check"}])
    data = json.loads(result)
    assert data["decision_id"] == "dec-1"
    assert len(data["chain"]) == 1


@pytest.mark.anyio
async def test_planning_reactor():
    result = await planning_reactor(revision="r64", changed_tasks=["P1"])
    data = json.loads(result)
    assert data["revision"] == "r64"
    assert "actions" in data


@pytest.mark.anyio
async def test_injection_block_register():
    result = await injection_block(action="register", block_id="block-1", content={"text": "test"})
    data = json.loads(result)
    assert data["status"] == "active"


@pytest.mark.anyio
async def test_injection_block_read():
    result = await injection_block(action="read", block_id="block-1")
    data = json.loads(result)
    assert "block_id" in data


@pytest.mark.anyio
async def test_injection_block_archive():
    result = await injection_block(action="archive", block_id="block-1")
    data = json.loads(result)
    assert data["status"] == "archived"


@pytest.mark.anyio
async def test_skill_master_list():
    result = await skill_master(action="list")
    data = json.loads(result)
    assert "skills" in data
    assert "defaults" in data


@pytest.mark.anyio
async def test_skill_master_resolve():
    result = await skill_master(action="resolve", skill_id="dom-memory")
    data = json.loads(result)
    assert "assigned" in data


@pytest.mark.anyio
async def test_contract_capture():
    result = await contract_capture(decision="test decision", plan_task="P1", tags=["test"])
    data = json.loads(result)
    assert data["captured"] is True
    assert data["plan_task"] == "P1"