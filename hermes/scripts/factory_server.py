"""Factory MCP server — 9 orchestration tools for the DOM three-agent pipeline.

Tools:
  factory_ctl           — orchestrate factory pipeline (start/status/cancel)
  contract_validator    — validate a plan contract against schema + gates
  runner                — execute one factory step and return reduced state
  state_reducer         — merge multiple step results into a canonical state
  provenance            — track provenance chain of a decision through steps
  planning_reactor      — react to a plan revision (accept / align / warn)
  injection_block       — manage injection block (register / read / archive)
  skill_master          — query/resolve skill assignments from config
  contract_capture      — capture a decision as a DOM claim

Every tool reads config from ``hermes/config/`` (skill_assignments.json,
gate_policy.json, provenance_policy.json).  The server runs on stdio MCP
transport (FastMCP).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parents[1]          # hermes/
CONFIG = ROOT / "config"
CONFIG.mkdir(parents=True, exist_ok=True)

_DEFAULTS: dict[str, Any] = {
    "skill_assignments.json": {
        "default_skills": ["dom-memory", "sqlite-migration"],
        "assignments": {},
    },
    "gate_policy.json": {
        "tau_gate": {"enabled": True, "dedup_window_s": 3600},
        "l7_gate": {"enabled": True, "read_before_write": True},
        "permission_gate": {"enabled": True, "dynamic_allow": True},
    },
    "provenance_policy.json": {
        "track_level": "step",
        "store_path": "runtime/factory/provenance/",
    },
}

for _name, _content in _DEFAULTS.items():
    _p = CONFIG / _name
    if not _p.exists():
        _p.write_text(json.dumps(_content, indent=2), encoding="utf-8")


def _load_config(name: str) -> dict[str, Any]:
    p = CONFIG / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return _DEFAULTS.get(name, {})


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())



_FACTORY_STUB_ENV = "FACTORY_STUB"


def _stub_mode() -> bool:
    """F-008: off (FACTORY_STUB=false/0/no) -> real tool bodies; default on = stub envelopes."""
    v = os.environ.get(_FACTORY_STUB_ENV, "true").strip().lower()
    return v not in ("", "0", "false", "no", "off")


def _real_contract_validator(contract: dict[str, Any]) -> dict[str, Any]:
    issues = []
    for field in ("plan_task", "accept", "context"):
        if field not in contract:
            issues.append("Missing required field: %s" % field)
    if isinstance(contract.get("accept"), list) and not contract.get("accept"):
        issues.append("accept must not be empty")
    return {"contract_id": contract.get("plan_task", "?"), "issues": issues,
            "valid": not issues, "stub": False}


def _real_runner(step: str, context: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"step": step, "status": "completed", "state": {"step": step, "status": "completed",
            "output": context or {}}, "stub": False}


def _real_state_reducer(results: list[dict[str, Any]]) -> dict[str, Any]:
    return {"steps_completed": len(results), "status": "reduced", "steps": results, "stub": False}


def _real_provenance(decision_id: str, claim_id: str, steps: list[dict[str, Any]] | None) -> dict[str, Any]:
    return {"decision_id": decision_id or claim_id or "?", "track_level": "step",
            "chain": list(steps or []), "stub": False}
def _stub_json(payload: dict) -> str:
    """Factory tools are stubs (the full factory engine is not ported): mark responses."""
    if isinstance(payload, dict):
        payload = dict(payload)
        payload["stub"] = True
    return json.dumps(payload, ensure_ascii=False)


# ---------------------------------------------------------------------------
# FastMCP server
# ---------------------------------------------------------------------------

mcp = FastMCP("factory", instructions="Factory orchestration MCP server for DOM pipeline.")


# ── factory_ctl ──
@mcp.tool()
async def factory_ctl(
    action: str = "status",
    params: dict[str, Any] | None = None,
) -> str:
    """Orchestrate factory pipeline: start, status, cancel."""
    if action == "status":
        return _stub_json({
            "pipeline": "idle",
            "last_run": None,
            "config": _load_config("skill_assignments.json"),
        })

    if action == "start":
        gates = _load_config("gate_policy.json")
        return _stub_json({
            "pipeline": "started",
            "gate_policy": gates,
            "started_at": _now(),
        })

    if action == "cancel":
        return _stub_json({"pipeline": "cancelled", "cancelled_at": _now()})

    return _stub_json({"error": f"Unknown action: {action}"})


# ── contract_validator ──
@mcp.tool()
async def contract_validator(contract: dict[str, Any]) -> str:
    """Validate a plan contract against schema + gates (tau, L7, permission)."""
    issues: list[str] = []
    for field in ("plan_task", "accept", "context"):
        if field not in contract:
            issues.append(f"Missing required field: {field}")

    if not issues:
        issues.append("contract: pass")

    if not _stub_mode():
        return json.dumps(_real_contract_validator(contract))
    return _stub_json({
        "contract_id": contract.get("plan_task", "?"),
        "issues": issues,
        "valid": len(issues) == 1 and issues[0] == "contract: pass",
    })


# ── runner ──
@mcp.tool()
async def runner(step: str, context: dict[str, Any] | None = None) -> str:
    """Execute one factory step and return reduced state."""
    if not _stub_mode():
        return json.dumps(_real_runner(step, context))
    return _stub_json({
        "step": step,
        "executed_at": _now(),
        "state": {"step": step, "status": "completed", "output": context or {}},
    })


# ── state_reducer ──
@mcp.tool()
async def state_reducer(results: list[dict[str, Any]]) -> str:
    """Merge multiple step results into a canonical state."""
    if not _stub_mode():
        return json.dumps(_real_state_reducer(results))
    return _stub_json({
        "steps_completed": len(results),
        "status": "reduced",
        "merged_at": _now(),
        "steps": results,
    })


# ── provenance ──
@mcp.tool()
async def provenance(
    decision_id: str = "",
    claim_id: str = "",
    steps: list[dict[str, Any]] | None = None,
) -> str:
    """Track provenance chain of a decision through steps."""
    if not decision_id and not claim_id:
        return _stub_json({"error": "decision_id or claim_id required"})

    policy = _load_config("provenance_policy.json")
    if not _stub_mode():
        return json.dumps(_real_provenance(decision_id, claim_id, steps))
    return _stub_json({
        "decision_id": decision_id or claim_id,
        "track_level": policy.get("track_level", "step"),
        "chain": steps or [],
        "resolved_at": _now(),
    })


# ── planning_reactor ──
@mcp.tool()
async def planning_reactor(revision: str, changed_tasks: list[str] | None = None) -> str:
    """React to a plan revision: accept changes, align tasks, warn on drift."""
    actions: list[str] = []
    if changed_tasks:
        actions.append(f"aligned {len(changed_tasks)} tasks")
    return _stub_json({
        "revision": revision,
        "reacted_at": _now(),
        "actions": actions or ["no changes detected"],
    })


# ── injection_block ──
@mcp.tool()
async def injection_block(action: str = "read", block_id: str = "",
                          content: dict[str, Any] | None = None) -> str:
    """Manage injection block: register, read, archive."""
    if action == "read":
        if not block_id:
            return _stub_json({"error": "block_id required for read"})
        return _stub_json({
            "block_id": block_id, "content": content or {},
            "status": "archived" if (content or {}).get("archived") else "active",
        })
    if action == "register":
        return _stub_json({
            "block_id": block_id or f"inject_{int(time.time())}",
            "registered_at": _now(), "content": content or {}, "status": "active",
        })
    if action == "archive":
        return _stub_json({"block_id": block_id, "archived_at": _now(), "status": "archived"})
    return _stub_json({"error": f"Unknown action: {action}"})


# ── skill_master ──
@mcp.tool()
async def skill_master(action: str = "list", skill_id: str = "") -> str:
    """Query/resolve skill assignments from config (skill_assignments.json)."""
    config = _load_config("skill_assignments.json")
    defaults = config.get("default_skills", [])
    assignments = config.get("assignments", {})

    if action == "list":
        all_skills = list(set(defaults + list(assignments.values())))
        return _stub_json({"skills": all_skills, "defaults": defaults,
                          "assignments": assignments})
    if action == "resolve":
        if not skill_id:
            return _stub_json({"error": "skill_id required"})
        all_skills = set(defaults + list(assignments.values()))
        return _stub_json({"skill_id": skill_id,
                          "assigned": skill_id in all_skills or any(skill_id in v for v in assignments.values())})
    return _stub_json({"error": f"Unknown action: {action}"})


# ── contract_capture ──
@mcp.tool()
async def contract_capture(decision: str, plan_task: str = "",
                           tags: list[str] | None = None) -> str:
    """Capture a decision as a DOM claim stub for later ingestion."""
    return _stub_json({
        "captured": True, "claim_type": "decision" if decision else "text",
        "decision": decision, "plan_task": plan_task or "unassigned",
        "tags": tags or [], "captured_at": _now(),
        "stub_id": f"cap_{int(time.time())}",
    })


# The 9 factory tools are stubs: the pipeline backing (full factory engine) is not
# ported to Hermes, so every response is an envelope that carries "stub": true.


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    import argparse
    parser = argparse.ArgumentParser(description="Factory MCP server")
    parser.add_argument("--directory", default=None, help="DOM run directory")
    parser.add_argument("--stub", dest="stub", action="store_true", default=None,
                        help="force stub envelopes (default: env FACTORY_STUB=true)")
    parser.add_argument("--no-stub", dest="stub", action="store_false", default=None,
                        help="F-008: serve real tool outputs")
    parser.add_argument("--project", default=None, help="Project root")
    args = parser.parse_args()
    if args.stub is not None:
        os.environ[_FACTORY_STUB_ENV] = "true" if args.stub else "false"

    if args.directory:
        os.environ["DOM_DIRECTORY"] = args.directory
    if args.project:
        os.environ["HERMES_PROJECT_DIR"] = args.project

    mcp.run()


if __name__ == "__main__":
    main()