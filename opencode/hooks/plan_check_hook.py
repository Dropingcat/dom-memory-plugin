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
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _inc_bootstrap(directory):
    """Metric #1: real bootstrap counter (announced_cache dedups source_id, not starts)."""
    p = Path(directory) / "inbox" / "bootstrap_count.json"
    try:
        n = 0
        if p.exists():
            try:
                n = json.loads(p.read_text(encoding="utf8")).get("count", 0)
            except (json.JSONDecodeError, OSError):
                n = 0
        n += 1
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"count": n}), encoding="utf8")
        return n
    except OSError:
        return -1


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

        # File-based announcement dedup: persists across subprocess invocations (fixes 10x distillate flood)
        announced_cache = directory / "inbox" / "announced_sources.json"
        _announced_sources = {}
        try:
            if announced_cache.exists():
                try:
                    _loaded = json.loads(announced_cache.read_text(encoding="utf8"))
                    if isinstance(_loaded, dict):
                        _announced_sources = {k: set(v) for k, v in _loaded.items()}
                    else:
                        _announced_sources = {"__global__": set(_loaded)}
                except (json.JSONDecodeError, OSError):
                    pass
        except Exception as _dir_err:
            print(f"plan_check_hook: announced_cache dir error: {_dir_err}", file=sys.stderr)

        module = sys.modules.get('plan_check_hook') or sys.modules['__main__']
        _prev = getattr(module, '_announced_sources', {})
        if isinstance(_prev, dict):
            for _k, _v in _prev.items():
                _announced_sources[_k] = _announced_sources.get(_k, set()) | _v
        elif isinstance(_prev, set):
            _announced_sources[session or "__global__"] = _announced_sources.get(session or "__global__", set()) | _prev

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
            print('[DOM project memory] memory started for this project (branch %s). Bootstrap #%d (counted in inbox/bootstrap_count.json; '
                  'announced_cache dedups source_id, this counts memory-starts — WHY this is in your prompt once per real '
                  'start: DOM memory did not exist before this session, and now you know it is the Nth start, not "once"). '
                  'Record decisions/findings with dom_claim; list claim types with dom_describe.'
                  % (started.get('main_branch', 'main'), _inc_bootstrap(directory)), file=sys.stderr)
        from mockup import planning
        from mockup.admission import Service
        svc = Service(directory, profile='lite', role=role, principal=principal)  # T-02
        # Rate-limit tracker: only announce each distillate source_id once per session
        module = sys.modules.get('plan_check_hook') or sys.modules['__main__']
        _announced_sources = getattr(module, '_announced_sources', {})
        if prompt.strip():
            try:  # П4.1/П4.4: statement capture; a failure never blocks the prompt
                from mockup import distillate
                res = distillate.capture(svc, prompt, session)
                if res.get('line'):
                    src_id = res.get('source_id', '')
                    _sess_set = _announced_sources.setdefault(session or "__global__", set())
                    if src_id and src_id not in _sess_set:
                        # distillate.capture() owns the agent-facing line (3-field: what/why/conditional-action).
                        # stdout = agent context (statement IS purposeful: traceable fact the agent may contest).
                        print(res.get('line', ''))
                        _sess_set.add(src_id)
                        module._announced_sources = _announced_sources
                        # Persist to file cache (survives subprocess restart)
                        try:
                            announced_cache.parent.mkdir(parents=True, exist_ok=True)
                            # Serialize dict[str, set] -> {session_id: [source_ids]}
                            _serializable = {k: list(v) for k, v in _announced_sources.items()}
                            announced_cache.write_text(json.dumps(_serializable, ensure_ascii=False), encoding="utf8")
                        except OSError:
                            pass
                    elif not src_id:
                        # distillate owns the format; no source_id = not traceable by source (WHY stated in the line itself)
                        print(res.get('line', ''), file=sys.stderr)
            except Exception as e:
                print('plan_check_hook: capture %s' % type(e).__name__, file=sys.stderr)
        # E-Anchor Engine: detect spec_variant claims, queue async processing
        try:
            # Wave 1: block-type classification on prompt text
            try:
                from scripts.block_router import classify_block
                _bt = classify_block(prompt or "")
                if _bt in ("numeric", "variable"):
                    # Direct-path handler: bypass heavy L1-L3
                    from scripts.handlers.numeric_handler import extract_numeric as _en
                    from scripts.handlers.variable_handler import extract_variables as _ev
                    _nc = _en(prompt)
                    _vc = _ev(prompt)
                    if _nc or _vc:
                        for _d in (_nc + _vc)[:3]:
                            print('[DOM project memory] E-Anchor data-block: %s=%s (WHY: numeric/variable fact extracted from your prompt '
                                  'and routed to DOM as type=data claim; no action needed — surfaced so you can contest it if wrong)'
                                  % (_d.get("key", _d.get("unit", "?")), _d.get("value", "?")), file=sys.stderr)
                # Wave 1: feedback loop (C3 — always on user prompt, not deep-only)
                _ql, _pat = (None, None)
                try:
                    from scripts.auto_claim import detect_feedback_in_text, feedback_loop, AdaptiveCriteria
                    _ql, _pat = detect_feedback_in_text(prompt or "")
                except ImportError:
                    pass
                if _ql:
                    try:
                        _crit = str(directory / "data" / "adaptive_criteria.json")
                        _ops = feedback_loop(prompt, [], AdaptiveCriteria(), _crit)
                        print('[DOM project memory] E-Anchor feedback: quality=%s pattern="%s" applied to AdaptiveCriteria (WHY: your '
                              'prompt contained feedback phrasing; thresholds shifted for next run; no action — this is an '
                              'internal state event, not an agent instruction)' % (_ql, _pat), file=sys.stderr)
                    except Exception as _fb_err:
                        print('eanchor_feedback: %s' % type(_fb_err).__name__, file=sys.stderr)
            except Exception as _w1_err:
                print('eanchor_wave1: %s' % type(_w1_err).__name__, file=sys.stderr)

            # H1: prompt section compressor — compress hook's own DOM context output
            # (the ~400 tok plan-state injection that goes into agent context each prompt)
            try:
                from scripts.prompt_compressor import compress_prompt, split_prompt, SECTION_ROUTES
                _prompt_sections = split_prompt(prompt or "")
                if _prompt_sections:
                    _cache_path = directory / "data" / "prompt_cache.json"
                    _cache = {}
                    if _cache_path.exists():
                        try:
                            _cache = json.loads(_cache_path.read_text(encoding="utf-8"))
                        except (json.JSONDecodeError, OSError):
                            _cache = {}
                    _report = compress_prompt(prompt, _cache)
                    # Persist updated cache (DROP_IF_CACHED hashes)
                    if _report.get("cache_updates"):
                        _cache.update(_report["cache_updates"])
                        _cache_path.parent.mkdir(parents=True, exist_ok=True)
                        _cache_path.write_text(json.dumps(_cache, ensure_ascii=False), encoding="utf-8")
                    # Log savings to stderr debug (not agent context — internal bookkeeping, WHY removed from prompt:
                    # compression-proof is not an agent fact; agent acts on DOM content, not byte counts)
                    try:
                        print('[prompt-compressor] %d sections, %d tokens saved (%s), actions=%s'
                              % (len(_report["sections"]), _report["tokens_saved"], _report["savings_pct"],
                                 {s["name"]: s["action"] for s in _report["sections"][:4]}), file=sys.stderr)
                    except Exception:
                        pass
            except Exception as _pc_err:
                print('prompt_compressor: %s' % type(_pc_err).__name__, file=sys.stderr)

            from scripts.eanchor_trigger import detect_spec_variant, check_duplicate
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
                    body = json.loads(base64.b64decode(b64_body).decode()) if b64_body else {}
                    text = body.get("text", "") if isinstance(body, dict) else str(body)
                    props = {"claim_id": cid, "anatomy": {"purpose": "spec_variant", "keywords": body.get("keywords", [])}}
                    candidate = detect_spec_variant(text, props)
                    if candidate:
                        # RGA quick extract for preview (sync, cheap, no LLM)
                        rga = ExecutionContract()
                        extraction = rga.extract(text)
                        evidence = rga.search_evidence(extraction)
                        # Queue async job for full E-Anchor processing (with dedup)
                        try:
                            inbox = directory / "inbox"
                            inbox.mkdir(parents=True, exist_ok=True)
                            session_id = session or "unknown"
                            job_filename = f"eanchor_{session_id[:12]}_{cid[:12]}.json"
                            job_path = inbox / job_filename
                            # Dedup: skip if job already queued
                            if not job_path.exists():
                                job = {"op": "eanchor", "claim_id": cid,
                                       "claim_text": text, "session": session_id,
                                       "mode": "deep" if extraction.missing_terms else "full",
                                       "queued_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
                                job_path.write_text(json.dumps(job, ensure_ascii=False))
                        except Exception as q_err:
                            print('eanchor_queue: %s' % type(q_err).__name__, file=sys.stderr)
                        # Quick verdict preview (sync, deterministic, no LLM)
                        # Only PENDING — never ADOPT without worker confirmation
                        print('[DOM project memory] Concept [%s] %s: queued E-Anchor (RGA: subj=%s, ev=%s)' %
                              (cid[:8], candidate.name,
                               extraction.subject[:20] if extraction.subject else '-',
                               'T' if evidence.results_found else 'F'), file=sys.stderr)
                except Exception as inner:
                    print('eanchor_claim: %s -> %s' % (cid[:12], type(inner).__name__), file=sys.stderr)
        except ModuleNotFoundError:
            pass
        except Exception as e:
            print('eanchor_error: %s' % type(e).__name__, file=sys.stderr)
        # Read completed E-Anchor results from done inbox and print summary
        try:
            done_dir = directory / "inbox" / "done"
            if done_dir.is_dir():
                for result_file in sorted(done_dir.glob("eanchor_*.result.json"))[:3]:
                    result = json.loads(result_file.read_text(encoding="utf-8"))
                    if result.get("status") == "completed":
                        verdict = result.get("verdict", "?") if isinstance(result, dict) else "?"
                        blockers = result.get("blockers") or (result.get("decision") or {}).get("blockers", [])
                        n_block = len(blockers) if isinstance(blockers, list) else 0
                        trace_full = (result.get("trace_id") or "?")
                        claim_ref = (result.get("claim_id") or result.get("source_id") or "?")
                        # Metric #4 fix (trace_id-full): full trace_id (not [:8]) + claim_id on the SAME line as the
                        # verdict → dom_find(trace_id) now joins to the claim stdout line (was: 8-char truncation in
                        # stderr vs full source_id in stdout, two ids, two channels, unjoinable). WHY kept (263-264).
                        print('[DOM project memory] E-Anchor: %s -> %s (trace=%s claim=%s) (WHY: spec_variant concept evaluated; '
                              'blockers=%d — see dom_find(trace_id="%s") to contest with evidence, no action if ADOPT/ADAPT)'
                              % (result.get("subject", "?"), verdict, trace_full, claim_ref[:12], n_block, trace_full),
                              file=sys.stderr)
                    elif result.get("status") == "failed":
                        err = (result.get("error") or "?")[:40]
                        cid = (result.get("claim_id") or "?")[:8]
                        # WHY in prompt (FAILED branch, was missing from audit + from this line):
                        # a spec_variant run errored — the concept was NOT evaluated, verdict is unknown, not REJECT.
                        # Agent action is conditional: re-run the pipeline for this claim_id, not contest evidence.
                        print('[DOM project memory] E-Anchor: %s -> FAILED (%s) (WHY: spec_variant run errored — verdict is '
                              'unknown, this is NOT a REJECT; trace_id lost. Action if you raised this concept: re-run '
                              'eanchor_orchestrator --concept-id %s; no evidence-contest, there is no verdict to contest.)'
                              % (cid, err, cid), file=sys.stderr)
            # Stale job detection: warn if jobs pending for > 60s
            inbox_dir = directory / "inbox"
            if inbox_dir.is_dir():
                now = time.time()
                for job_file in sorted(inbox_dir.glob("eanchor_*.json"))[:3]:
                    try:
                        job = json.loads(job_file.read_text(encoding="utf-8"))
                        queued = job.get("queued_at", "")
                        # Simple age check: if file older than 60s, worker may be offline
                        age = now - job_file.stat().st_mtime
                        if age > 60:
                            print('[DOM project memory] E-Anchor: %s pending for %.0fs — worker may be offline' %
                                  (job_file.stem[:16], age), file=sys.stderr)
                    except Exception:
                        pass
        except Exception as e:
            print('eanchor_results: %s' % type(e).__name__, file=sys.stderr)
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
            # File-based dedup: same request text only sent once per session (fixes 11x plan-check flood)
            # Use plugin_directory() (stable) not argv[0] (may vary between hook invocations)
            from mockup.paths import plugin_directory as _plugin_dir
            _stable_dir = Path(_plugin_dir()) if not argv else directory
            req_cache = _stable_dir / "inbox" / "last_request.json"
            req_text = request.get('text', '')
            req_digest = hashlib.sha256(req_text.encode()).hexdigest()
            skip_request = False
            if req_cache.exists():
                try:
                    cached = json.loads(req_cache.read_text(encoding="utf8"))
                    if cached.get('digest') == req_digest and cached.get('count', 0) >= 1:
                        skip_request = True  # 2nd+ occurrence: skip (was >=2, now >=1)
                    cached['count'] = cached.get('count', 0) + 1
                    cached['digest'] = req_digest
                    req_cache.write_text(json.dumps(cached, ensure_ascii=False), encoding="utf8")
                except (json.JSONDecodeError, OSError):
                    req_cache.parent.mkdir(parents=True, exist_ok=True)
                    req_cache.write_text(json.dumps({"digest": req_digest, "count": 1}, ensure_ascii=False), encoding="utf8")
            else:
                req_cache.parent.mkdir(parents=True, exist_ok=True)
                req_cache.write_text(json.dumps({"digest": req_digest, "count": 1}, ensure_ascii=False), encoding="utf8")
            
            with svc.store.read() as c:
                last_change = c.execute('SELECT COALESCE(MAX(seq),0) FROM plan_checks WHERE changed=1').fetchone()[0]
                asked = c.execute("SELECT 1 FROM plan_checks WHERE kind='request' AND seq>?", (last_change,)).fetchone()
            if not asked and not skip_request:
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
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as e:
        import traceback
        print(f"plan_check_hook FATAL: {type(e).__name__}: {e}", file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        sys.exit(0)
