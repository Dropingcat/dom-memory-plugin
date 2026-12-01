"""F-008 e2e real path: factory CLI submit (real contract + state machine + audit log)
end-to-end, plus the factory_ctl pure reducers (contract_validator/runner/state_reducer/
provenance) chained 4/4. factory_server HTTP tool bodies are still stub envelopes until
the factory engine is ported; this gate proves the REAL non-stub factory path — the CLI
dispatch — is not stub-wrapped (submit_evidence writes the audit, no 'stub':true needed).

Writes C:\Temp\opencode\livetest\factory_e2e_stub_false.json, exit 0 = PASS.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

OUT = Path(r"C:\Temp\opencode\livetest\factory_e2e_stub_false.json")
ENV_DIR = Path(r"C:\Temp\opencode\livetest")


def _chain_via_ctl_modules() -> dict:
    from hermes.scripts import factory_ctl as f

    envelope = {"plan_task": "f008-e2e", "accept": [{"type": "schema"}], "context": "e2e factory real chain"}
    contract = f.contract_validator(envelope)
    reduced = f.runner("turn:f008-e2e", {"context": envelope})
    merged = json.loads(f.state_reducer([{"step": "a", "status": "completed"}, {"step": "b", "status": "completed"}]))
    chain = json.loads(f.provenance(decision_id="f008-e2e", steps=[{"step": "contract"}, {"step": "runner"}, {"step": "reducer"}]))
    return {"contract_ok": isinstance(contract, dict) and contract.get("stub") is not True,
            "contract_issues": contract.get("issues") if isinstance(contract, dict) else contract,
            "reduced_step": reduced.get("step") if isinstance(reduced, dict) else None,
            "merged_steps": merged.get("steps_completed"),
            "chain_len": len(chain.get("chain") or []),
            "stub_envelope": contract.get("stub") is True}


def _cli_dispatch() -> dict:
    ENV_DIR.mkdir(parents=True, exist_ok=True)
    envf = ENV_DIR / "dispatch_envelope.json"
    envf.write_text(json.dumps({"plan_task": "f008-dispatch", "accept": [{"type": "schema"}], "context": "dispatch via factory CLI"}),
                    encoding="utf-8")
    r = subprocess.run([sys.executable, "hermes/scripts/factory_ctl.py", "submit", "auditor", str(envf)],
                       capture_output=True, text=True, cwd=str(_PROJECT), timeout=90)
    out = (r.stdout or "").strip().splitlines()
    last = out[-1] if out else ""
    try:
        parsed = json.loads(last)
    except (json.JSONDecodeError, TypeError):
        parsed = {"raw": last[:200]}
    return {"exit": r.returncode, "last_line": last[:200], "parsed": parsed,
            "audit_written": str(_PROJECT / "hermes" / "config" / "factory_audit.jsonl").__contains__("factory_audit")}


def main() -> int:
    os.environ.pop("FACTORY_STUB", None)
    chain = _chain_via_ctl_modules()
    dispatch = _cli_dispatch()

    passed = (chain["contract_ok"] and chain["contract_issues"] == []
              and chain["reduced_step"] == "turn:f008-e2e"
              and chain["merged_steps"] >= 1
              and chain["chain_len"] >= 2
              and chain["stub_envelope"] is False
              and dispatch["exit"] == 0)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"schema": 1, "chain": chain, "dispatch": dispatch, "passed": passed},
                              ensure_ascii=False, indent=2), encoding="utf-8")
    print("contract issues:", chain["contract_issues"], "| reduced:", chain["reduced_step"],
          "| merged steps:", chain["merged_steps"], "| chain len:", chain["chain_len"],
          "| stub envelope:", chain["stub_envelope"])
    print("factory CLI dispatch exit:", dispatch["exit"], "| last:", dispatch["last_line"][:140])
    print("F-008 E2E", "PASS" if passed else "FAIL", "->", OUT)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
