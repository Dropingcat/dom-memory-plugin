"""Duty mode inside the host session: UserPromptSubmit hook.

On every user prompt (cheap: a few SQLite reads) it
1. starts the project memory when this is the first task (no ``dom.sqlite3``
   yet): the prompt is recorded verbatim as the root request claim, so a host
   plugin needs no separate init step -- connect it and the first task creates
   the memory of this project;
2. takes in plans queued by ``plan_hook`` (``<run>/inbox``);
3. when a plan check is due (``DOM_CHECK_EVERY`` looks without a change,
   default 10) or no plan is known at all, prints the request once per change.
   Claude Code adds a UserPromptSubmit hook's stdout to the model's context,
   so the agent sees the request and answers with ``dom_plan_ingest``.

Every prompt also counts as one look at the plan.  Silent when the memory is
absent and there is nothing to record (``DOM_AUTOSTART=0`` or an empty
prompt).  Never blocks: any failure exits 0.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def payload(raw):
    """-> (prompt, session) from a host payload: Claude JSON or a plain prompt (OpenCode)."""
    text = (raw or '').strip()
    if text.startswith('{'):
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            prompt = data.get('prompt')
            session = data.get('session_id')
            return (prompt if isinstance(prompt, str) else '', session if isinstance(session, str) and session.strip() else None)
    return raw or '', None


def autostart(directory, prompt, role, principal):
    """First task of this project: create the memory and record the request verbatim."""
    from mockup.admission import Service
    directory.mkdir(parents=True, exist_ok=True)
    return Service(directory, profile='lite', role=role, principal=principal).start(request=prompt)


def main(argv=None):
    try:
        prompt, session = payload(sys.stdin.read())
        session = session or (os.environ.get('DOM_SESSION') or None)
        if session:  # L4: the host hook's sessionID is the session identity here
            os.environ['DOM_SESSION'] = session
            os.environ['DOM_SESSION_SOURCE'] = 'hook'
            os.environ['DOM_ORIGIN'] = 'hook'
        sys.path.insert(0, str(ROOT))
        from mockup.paths import plugin_directory
        directory = Path(argv[0]).resolve() if argv else plugin_directory()
        role = os.environ.get('DOM_ROLE') if os.environ.get('DOM_ROLE') in ('owner', 'author', 'reviewer') else 'owner'
        principal = os.environ.get('DOM_PRINCIPAL') or None  # T-02
        if not (directory / 'dom.sqlite3').exists():
            if os.environ.get('DOM_AUTOSTART') == '0' or not prompt.strip():
                return 0
            try:
                started = autostart(directory, prompt, role, principal)
            except Exception as e:  # a broken start must not block the agent, and must not stay silent
                print('plan_check_hook: start %s' % type(e).__name__, file=sys.stderr)
                return 0
            print('[DOM project memory] memory started for this project (branch %s): the request is recorded '
                  'verbatim as the root claim. Record decisions and findings with dom_claim; dom_describe lists the types.'
                  % started.get('main_branch', 'main'))
        from mockup import planning
        from mockup.admission import Service
        svc = Service(directory, profile='lite', role=role, principal=principal)  # T-02
        if prompt.strip():
            try:  # П4.1/П4.4: statement capture; a failure never blocks the prompt
                from mockup import distillate
                res = distillate.capture(svc, prompt, session)
                if res.get('line'):
                    print(res['line'])
            except Exception as e:
                print('plan_check_hook: capture %s' % type(e).__name__, file=sys.stderr)
        # E-Anchor Engine: detect spec_variant claims and trigger pipeline (L0-L5)
        eanchor_processed = set()
        try:
            from scripts.eanchor_trigger import detect_spec_variant, check_duplicate
            from scripts.eanchor_orchestrator import run_pipeline, MODES
            from scripts.rga_cycles import ExecutionContract
            import base64
            with svc.store.read() as c:
                variant_claims = c.execute(
                    "SELECT c.claim_id, c.body_b64 FROM claims c "
                    "JOIN claim_anatomy a ON a.claim_id=c.claim_id "
                    "WHERE a.purpose = 'spec_variant' AND c.archived=0 "
                    "ORDER BY c.created_at DESC LIMIT 5"
                ).fetchall()
            for row in variant_claims:
                cid, b64_body = row
                try:
                    if cid in eanchor_processed:
                        continue
                    body = json.loads(base64.b64decode(b64_body).decode()) if b64_body else {}
                    text = body.get("text", "") if isinstance(body, dict) else str(body)
                    props = {"claim_id": cid, "anatomy": {"purpose": "spec_variant", "keywords": body.get("keywords", [])}}
                    candidate = detect_spec_variant(text, props)
                    if candidate and not check_duplicate(candidate, list(eanchor_processed)):
                        eanchor_processed.add(cid)
                        # RGA v2: structured extraction feeds into E-Anchor heuristics
                        rga = ExecutionContract()
                        extraction = rga.extract(text)
                        evidence = rga.search_evidence(extraction)
                        # RGA data mapped to fields that E-Anchor heuristics consume:
                        # E15 reads boundaries -> RGA missing_terms
                        # E16 reads defined_terms -> RGA extraction fields
                        # E17 reads assumptions -> evidence_summary
                        concept_dict = {
                            "concept_id": cid, "name": candidate.name,
                            "claim_text": text,
                            "source_ref": evidence.tool_used if evidence.results_found else None,
                            "purpose": "spec_variant",
                            "boundaries": extraction.missing_terms,
                            "defined_terms": [extraction.subject, extraction.action, extraction.mechanism],
                            "assumptions": [evidence.summary] if evidence.summary else [],
                            "evidence_summary": evidence.summary,
                        }
                        # Mode selection: fast if evidence found, full if missing terms, deep if high stakes
                        mode = "fast" if evidence.results_found else ("deep" if extraction.missing_terms else "full")
                        trace = run_pipeline(concept_dict, mode=mode)
                        verdict_str = trace.decision.verdict if trace.decision else "ERROR"
                        print('[DOM project memory] E-Anchor [%s] %s: %s -> %s  (RGA: subj=%s, ev=%s)' %
                              (trace.trace_id[:8], candidate.name, mode.upper(), verdict_str,
                               extraction.subject[:20] if extraction.subject else '-',
                               'T' if evidence.results_found else 'F'), file=sys.stderr)
                        # Integration checkpoint
                        try:
                            from scripts.checkpoint_hook import checkpoint_create
                            checkpoint_create(svc, session or 'unknown', principal or 'hook',
                                              trace.trace_id[:8] or 'unknown',
                                              'heuristic_' + verdict_str.lower(), 0, directory)
                        except Exception as cp_err:
                            print('eanchor_checkpoint: claim %s -> %s' % (cid, type(cp_err).__name__), file=sys.stderr)
                except Exception as inner:
                    print('eanchor_claim: %s -> %s' % (cid[:12], type(inner).__name__), file=sys.stderr)
        except ModuleNotFoundError:
            pass  # E-Anchor modules not installed - skip
        except Exception as e:
            print('eanchor_error: %s' % type(e).__name__, file=sys.stderr)
        check_every = int(os.environ.get('DOM_CHECK_EVERY') or 10)
        status = svc.plan_status(check_every)  # drains the inbox first
        if status.get('status') == 'CHAIN_BROKEN':  # QA004 F-26: say it, every prompt, until fixed
            print('[DOM project memory] CHAIN_BROKEN: the memory database was edited outside the server. '
                  'Writes are refused. Tell the user before relying on the memory.')
            return 0
        if status.get('status') != 'PLAN_STATUS':
            return 0
        if status['has_plan'] and not status['project_closed']:
            planning.record_check(svc, 'agent', None, False, 'check', 'user prompt', session=session)
            status = svc.plan_status(check_every)
        request = status.get('request')
        if request is not None:
            with svc.store.read() as c:
                last_change = c.execute('SELECT COALESCE(MAX(seq),0) FROM plan_checks WHERE changed=1').fetchone()[0]
                asked = c.execute("SELECT 1 FROM plan_checks WHERE kind='request' AND seq>?", (last_change,)).fetchone()
            if not asked:
                planning.record_check(svc, 'agent', None, False, 'request', request['kind'], session=session)
                print('[DOM project memory] ' + request['text'])
                return 0
        # Baseline pointer: keep the plan/claims index visible even when no
        # check is due and no plan file arrived.  Pointers only; no claim bodies.
        if status.get('has_plan'):
            try:
                # P6.1: Pre-flight Schema Sync Gate — проверка схемы перед brief
                from scripts.schema_sync_gate import run_gate
                gate_result = run_gate(directory, principal=principal or 'plan_check_hook')
                if gate_result.get('migrated', 0) > 0:
                    print('[DOM project memory] schema_sync_gate: migrated %d item(s) to v2'
                          % gate_result['migrated'], file=sys.stderr)
            except Exception as e:
                print('plan_check_hook: schema_sync_gate %s' % type(e).__name__, file=sys.stderr)
            # П9.1: check schema_version for all plan items and log mismatches
            try:
                from mockup import planning
                from scripts.schema_sync_gate import SCHEMA_VERSION_KEY, REQUIRED_SCHEMA_VERSION
                with svc.store.read() as c:
                    items = [dict(row) for row in c.execute(
                        "SELECT v.*, b.branch FROM current_plan_tasks v "
                        "LEFT JOIN plan_branches b ON b.plan_task_id=v.plan_task_id "
                        "WHERE v.archived=0 ORDER BY v.path"
                    )]
                for item in items:
                    with svc.store.read() as c2:
                        hdr = planning._header_claim(c2, item['plan_task_id'])
                        if not hdr:
                            continue
                        props = planning._properties(c2, hdr) or {}
                        sv = props.get(SCHEMA_VERSION_KEY, '1.0')
                        branch = item.get('branch') or '?'
                    print('[schema_version] branch=%s schema=%s required=%s' %
                          (branch, sv, REQUIRED_SCHEMA_VERSION), file=sys.stderr)
            except Exception as e:
                print('plan_check_hook: schema_version check %s' % type(e).__name__, file=sys.stderr)
            try:
                from mockup.brief import project_brief
                print(project_brief(svc))
            except Exception as e:
                print('plan_check_hook: brief %s' % type(e).__name__, file=sys.stderr)
        return 0
    except Exception as e:
        print('plan_check_hook: %s' % type(e).__name__, file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
