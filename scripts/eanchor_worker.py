#!/usr/bin/env python3
"""scripts/eanchor_worker.py — async E-Anchor worker.

Processes inbox jobs from <project>/.dom-memory/main/inbox/eanchor_*.json.
Each job: reads spec_variant claim, runs RGA+E-Anchor with LLM,
writes result as DOM claim + checkpoint.

Run as background: python scripts/eanchor_worker.py --directory <path>
Or triggered by plan_check_hook via inbox.

stdlib-only. Fail-open.
"""
from __future__ import annotations
import json, os, sys, time, uuid
from pathlib import Path
from typing import Optional


def process_job(job_path: Path, directory: Path) -> dict:
    """Process one E-Anchor job.

    1. Read job spec
    2. Run RGA extraction + E-Anchor pipeline
    3. Write result to watcher.log + job done file
    4. Return result summary
    """
    spec = json.loads(job_path.read_text(encoding="utf-8"))
    claim_id = spec.get("claim_id", "unknown")
    claim_text = spec.get("claim_text", "")
    mode = spec.get("mode", "full")

    result = {
        "claim_id": claim_id,
        "status": "processing",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }

    # Mark as processing (crash recovery marker)
    try:
        processing_path = job_path.with_suffix(".processing")
        processing_path.write_text(json.dumps({"started_at": result["started_at"]}))
    except Exception:
        pass

    try:
        # RGA structured extraction
        from scripts.rga_cycles import ExecutionContract
        rga = ExecutionContract()
        extraction = rga.extract(claim_text)
        evidence = rga.search_evidence(extraction)

        # E-Anchor pipeline
        from scripts.eanchor_orchestrator import run_pipeline
        concept_dict = {
            "concept_id": claim_id, "name": extraction.subject or claim_text[:30],
            "claim_text": claim_text,
            "source_ref": evidence.tool_used if evidence.results_found else None,
            "purpose": "spec_variant",
            "boundaries": extraction.missing_terms,
            "defined_terms": [extraction.subject, extraction.action, extraction.mechanism],
            "assumptions": [evidence.summary] if evidence.summary else [],
        }
        trace = run_pipeline(concept_dict, mode=mode)

        # E-Anchor result
        verdict_str = trace.decision.verdict if trace.decision else "ERROR"
        trace_id = trace.trace_id if hasattr(trace, 'trace_id') else f"trace:{uuid.uuid4().hex[:12]}"

        # Build result
        result.update({
            "status": "completed",
            "verdict": verdict_str,
            "trace_id": trace_id,
            "mode": mode,
            "evidence_found": evidence.results_found,
            "subject": extraction.subject[:30] if extraction.subject else "",
            "missing_terms": extraction.missing_terms[:3] if extraction.missing_terms else [],
        })

    except Exception as exc:
        result.update({
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
        })
    finally:
        # Clean up processing marker
        try:
            processing_path = job_path.with_suffix(".processing")
            if processing_path.exists():
                processing_path.unlink()
        except Exception:
            pass

    result["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")

    # Atomic write: .tmp → rename → delete job (reverse of delete-then-write)
    try:
        done_dir = job_path.parent / "done"
        done_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = done_dir / f"{job_path.stem}.result.tmp"
        result_path = done_dir / f"{job_path.stem}.result.json"
        tmp_path.write_text(json.dumps(result, ensure_ascii=False, indent=2))
        tmp_path.rename(result_path)  # atomic on same filesystem
        job_path.unlink()  # delete job only AFTER done file exists
    except Exception:
        pass

    # Write result to watcher.log (fail-open)
    log_path = directory / "watcher.log"
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"event": "eanchor_worker", **result}) + "\n")
    except Exception:
        pass

    return result


def drain_inbox(directory: Path, max_jobs: int = 5) -> list[dict]:
    """Process all pending E-Anchor jobs."""
    inbox = directory / "inbox"
    if not inbox.is_dir():
        return []
    results = []
    for job in sorted(inbox.glob("eanchor_*.json"))[:max_jobs]:
        r = process_job(job, directory)
        results.append(r)
    return results


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="E-Anchor async worker")
    p.add_argument("--directory", type=Path, default=None,
                   help="DOM run directory")
    p.add_argument("--once", action="store_true",
                   help="Process queue and exit")
    p.add_argument("--watch", action="store_true",
                   help="Watch queue and process every 10s")
    args = p.parse_args(argv)

    if args.directory:
        directory = args.directory
    else:
        from mockup.paths import plugin_directory
        directory = plugin_directory()

    if args.watch:
        print(f"eanchor_worker: watching {directory}/inbox/", file=sys.stderr)
        while True:
            results = drain_inbox(directory)
            for r in results:
                print(f"  {r['claim_id'][:12]} -> {r.get('verdict', r.get('status', '?'))}",
                      file=sys.stderr)
            time.sleep(10)
    else:
        results = drain_inbox(directory)
        for r in results:
            print(f"{r['claim_id'][:12]} -> {r.get('verdict', r.get('status', '?'))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())