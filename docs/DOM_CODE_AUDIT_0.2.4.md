# DOM Memory Plugin — Code Audit

**Audited snapshot:** `opencode-dom-memory-plugin.zip`  
**Declared version:** `0.2.4`  
**Review date:** 2026-11-19  
**Scope:** source code, host adapters, plan ingestion, claim extraction, MCP dispatch, packaging/sync script, available tests.  
**Not performed:** live testing inside an actual OpenCode or Claude Code desktop session; production security certification; inspection of the supplied `.dom-memory` SQLite contents.

## Executive summary

The source is not just a README prototype: several substantial mechanisms are implemented and the Claude/OpenCode engine copies are currently aligned. However, the audit found multiple defects in the live OpenCode execution path, including plan/context loss, cross-project plan selection risk, and synchronous subprocess execution in hooks. The Python MCP server also performs potentially long provider calls synchronously inside an async handler. The test scripts exercise useful scenarios, but the default `pytest` command discovers none of them.

**Release assessment:** suitable for continued experimental development and controlled single-project use; not ready to be described as a hardened, multi-project or production-authenticated memory service. Fix the P1 findings before relying on plan context as a durable project record.

No P0 defect was confirmed in this pass. The most urgent findings are P1.

## Findings at a glance

| ID | Severity | Finding | Main location | Evidence |
|---|---|---|---|---|
| DOM-001 | P1 | Unchanged plan file is classified as stale after DOM ingests it | `opencode/hooks/plan_hook.py:390-412`; mirrored in `claude/` | `check_plan_context.py` fails/flakes with `QUEUED_STALE` |
| DOM-002 | P1 | Discussion-only updates are suppressed; failed plan imports are marked consumed before success | `opencode/index.js:264-276` | Reproduced through `register()`; property count stayed 12 → 12 after new discussion |
| DOM-003 | P1 | Default global plan directory is not bound to a project | `opencode/index.js:69-89,161-169`; `plan_hook.py:312-319` | Static data-flow review; stamp contains no project identity |
| DOM-004 | P1 | OpenCode hooks synchronously block the Node event loop | `opencode/index.js:39,195-205,242-245,254-275` | Direct `spawnSync` call, default timeout 60 s |
| DOM-005 | P1 | Async MCP handler performs synchronous dispatch and can block for provider timeout | `opencode/mockup/server.py:472-475`; `llm.py:146,173-184,289` | Synchronous SDK/subprocess calls; default timeout 600 s |
| DOM-006 | P2 | Upstream sync omits three imported engine modules | `tools/sync_from_upstream.py:24-26,39-44` | Import/reference scan; current trees happen to match |
| DOM-007 | P2 | Provider output validation is incomplete; malformed fields cause `AttributeError` | `opencode/mockup/llm.py:206-258,289-305` | Reproduced two malformed JSON shapes |
| DOM-008 | P2 | Standard pytest run discovers zero tests; no CI workflow present | `tests/`, `pyproject.toml` | `pytest -q` exits 5: “no tests ran” |
| DOM-009 | P2 | Local OpenCode configuration with machine-specific paths is included in the archive and not ignored | `.opencode/opencode.json`, `.gitignore` | File inspection |
| DOM-010 | Release gate | Identity and external integrations remain simulation-grade, not production authentication | `ports.py:1,24-38`; `server.py:32-39,520-567`; `admission.py:294-297` | Explicit implementation behavior and module documentation |

---

## Detailed findings

### DOM-001 — The stale-plan test compares timestamps from different lifecycle events

**Severity: P1 — data/context ingestion can be rejected.**  
**Location:** `opencode/hooks/plan_hook.py:390-412` and the corresponding Claude copy.

The hook reads the plan file's filesystem `mtime` and compares it to `plan_source_info(...).last_changed_at` (lines 399-406). But `last_changed_at` is the time DOM recorded the plan, which necessarily occurs after the source file was written. If the gap between writing the plan file and DOM recording it exceeds the one-second tolerance, a later ingest of the very same unchanged file is classified `QUEUED_STALE`. The passage of time after the ingest is not the cause; the faulty comparison is between source-file time and DOM-ingestion time.

This breaks an explicitly intended workflow: use an unchanged plan file with a later discussion to update per-task context without moving the plan revision. The scenario in `tests/check_plan_context.py:141-153` expects `PLAN_UNCHANGED`, but the hook can queue it as stale. During repeated runs the Claude copy failed consistently and the OpenCode copy was timing-dependent.

**Root cause:** file modification time is being compared with the server's ingestion time as though both represented the same source revision. They do not.

**Recommended correction:**

1. At ingest, persist the source file's content digest and observed source metadata (`mtime`, size, optional host revision) alongside the plan revision.
2. On the next call, compare source content/revision against that stored source snapshot, not against `last_changed_at`.
3. An unchanged digest must remain eligible for context enrichment; it should return `PLAN_UNCHANGED` and version the context properties.
4. A stale/foreign plan decision must be based on an explicit source base revision or project/session association, not a clock comparison alone.
5. Add a regression test that waits more than one second between the first and second hook call, changes only the discussion, and verifies that the context is versioned without changing the plan revision.

### DOM-002 — OpenCode deduplication ignores discussion changes and consumes the digest before success

**Severity: P1 — lost context updates and lost retries.**  
**Location:** `opencode/index.js:264-276`.

The context hook builds `discussionFromMessages(event?.messages)` and passes it to `ingestPlan`, but the guard only compares the hash of plan-file text (`current` versus `last`, lines 267-271). When the plan text is unchanged and a new user/assistant discussion is appended, the guard skips `ingestPlan` entirely. The new discussion is not distilled into claim contexts.

This was reproduced using a Node harness that registered the plugin and invoked the `context` hook twice with the same plan file but additional discussion in the second event. The stored context-property count remained **12 before and 12 after**.

There is a second defect in the same block: `planDigests.set(sessionID, current)` runs before `ingestPlan(...)` completes. If the Python hook fails, times out, queues the plan, or returns an error, the same digest is still treated as consumed for that session. A retry is suppressed until the plan file changes or the plugin is restarted.

**Recommended correction:**

- Compute a composite fingerprint from `plan_digest + discussion_digest + project_id + session_id` (or maintain independent plan and discussion fingerprints).
- Only persist the consumed fingerprint after an accepted result (`PLAN_INGESTED` or `PLAN_UNCHANGED`).
- Keep failures and queued/conflict states retryable, with bounded backoff and a visible diagnostic status.
- Add a Node-level integration test that checks discussion-only changes and failed-hook retry behavior. A Python-only test of `plan_hook.py` cannot cover this adapter bug.

### DOM-003 — The default OpenCode plan directory is global and is not project-scoped

**Severity: P1 — potential cross-project contamination.**  
**Location:** `opencode/index.js:69-89,161-169`; `opencode/hooks/plan_hook.py:312-319`.

The default `planDir` is `~/.opencode/plan` (line 169). `newestPlanFile()` scans that directory and selects the newest recent Markdown file without a project identifier or project affinity check (lines 69-89). The selected file is then ingested into the current `projectDir`'s DOM directory.

The consumption sidecar records `file`, `session`, `principal`, `revision`, `digest`, and time, but no `project_id` or workspace identity (`plan_hook.py:312-319`). This means the default selection path cannot prove that the newest plan belongs to the current project. With multiple OpenCode projects/sessions using the shared plan directory, one project's plan can be attached to another project's memory. The foreign-session stamp may then prevent the intended project from ingesting it.

**Recommended correction:**

- Prefer a project-specific plan directory, or require `options.planDir` to be project-local.
- Persist an unambiguous project/workspace identity in the stamp and in the plan metadata.
- Reject a plan whose project identity does not match `projectDir`.
- If the host API does not expose reliable plan ownership, do not infer ownership from “newest file”; make plan selection explicit.
- Add a two-project E2E test with a shared default plan directory and interleaved context events.

### DOM-004 — Hook subprocess calls block the OpenCode plugin event loop

**Severity: P1 — host responsiveness and hook latency.**  
**Location:** `opencode/index.js:39,195-205,242-245,254-275`.

The plugin imports `spawnSync` and uses it in `run()`. The prompt hook calls `planCheck()` synchronously on each user prompt; the context hook can synchronously call `ingestPlan()`. The default timeout is 60,000 ms (`index.js:170`). While `spawnSync` waits, Node's event loop is blocked. This conflicts with the comments in the plugin and README that say hooks never block the session.

Even if normal runs are quick, a cold Python startup, SQLite lock, filesystem delay, or stuck hook can freeze the plugin host for up to the configured timeout.

**Recommended correction:**

- Replace `spawnSync` with asynchronous `spawn` and make hook callbacks async.
- Enforce a hard timeout by killing the child process and collecting bounded stdout/stderr.
- Coalesce duplicate in-flight work per session so repeated context events do not spawn parallel imports.
- Use a short timeout for prompt-duty checks and a separate budget for plan ingestion.
- Add tests with a deliberately slow child process and assert that unrelated hook callbacks remain responsive.

### DOM-005 — MCP's async tool handler calls blocking domain/provider code inline

**Severity: P1 — a single slow extraction can stall the stdio server.**  
**Location:** `opencode/mockup/server.py:472-475`; `opencode/mockup/llm.py:97,140-184,289`.

`call_tool` is declared `async`, but it calls `dispatch(...)` directly and synchronously. The dispatch path can reach `Service.extract()`, which calls the configured provider inline (`llm.py:289`). The Anthropic client timeout defaults to 600 seconds (`llm.py:97,146`); the external command provider also defaults to 600 seconds (`llm.py:179-184`). A network stall or slow command therefore blocks the event loop handling stdio MCP requests for up to ten minutes.

**Recommended correction:**

- Run blocking provider and domain operations in a bounded worker thread (`anyio.to_thread.run_sync`) or provide fully async provider adapters.
- Keep SQLite write sections short and never hold a DB transaction while waiting for a model or external process.
- Separate provider timeout from tool/server request timeout; return a typed `PROVIDER_TIMEOUT` or `PROVIDER_UNAVAILABLE` result.
- Add an integration test that starts a slow provider call and verifies that an independent read-only MCP tool still responds.

### DOM-006 — The upstream sync script omits imported engine modules

**Severity: P2 — future release drift.**  
**Location:** `tools/sync_from_upstream.py:24-26,39-44`.

`SERVER_MODULES` lists a fixed subset of `mockup` modules. The codebase also imports/uses `distillate.py`, `plan_context.py`, and `runlog.py`, but these files are not copied by `sync_engine()`. A future upstream change to those modules will not be propagated to either `claude/` or `opencode/` by the advertised sync script.

The current snapshot's Claude and OpenCode copies of the relevant engine files are byte-identical, and the packaged OpenCode archive matches the inspected source for the checked modules. So this is a latent release-process defect, not evidence that the current two trees already diverge.

**Recommended correction:**

- Copy all `mockup/*.py` modules from upstream (with an explicit allow/deny list only where necessary), or expand the list to include all runtime modules.
- Add a sync verification step that compares SHA-256 for every module in the package between upstream, Claude, and OpenCode trees.
- Make the build fail if a runtime module exists upstream but is absent from either host tree.

### DOM-007 — Provider candidate shape is not validated before normalization

**Severity: P2 — malformed provider output turns into generic internal errors.**  
**Location:** `opencode/mockup/llm.py:206-258,289-305`; same code exists in `claude/`.

`normalise()` validates that `candidates` is a list and that candidate `text` is a non-empty string. It does not validate the types of nested fields:

- `fields` is assumed to be a mapping and `.items()` is called (`line 234`).
- `units` and `notation` are assumed to be strings and passed to `_pairs()`, which calls `.split()` (`lines 206-212,236,240`).
- `keywords` is expected to be an iterable of strings but a string is also iterable and would be split into individual characters (`line 252`).

The extraction fallback catches `ProviderUnavailable`, `ValueError`, `KeyError`, and `TypeError`, but not `AttributeError` (`lines 300-305`). A malformed JSON response from the command provider can therefore escape the normalization/fallback path and become `INTERNAL_ERROR` at the MCP boundary.

This was reproduced directly:

- `fields: ["not", "mapping"]` → `AttributeError: 'list' object has no attribute 'items'`.
- `units: ["not", "a", "string"]` → `AttributeError: 'list' object has no attribute 'split'`.

**Recommended correction:**

- Validate the complete runtime schema before normalization: object root; list candidates; mapping fields; string units/notation; list-of-string keywords; bounded string lengths.
- Use a dedicated `InvalidProviderOutput` exception and route it through deterministic fallback (or a typed refusal, according to the configured policy).
- Treat string `keywords` as invalid instead of silently converting it into character tags.
- Add parametrized tests for every malformed nested field and for non-object JSON roots.

### DOM-008 — The standard test command does not execute the scenario suite

**Severity: P2 — regression gate is effectively absent.**  
**Location:** `tests/`, `pyproject.toml`.

The test files are named `check_*.py` and `smoke_cold_start.py`; they are executable scenario scripts, not pytest-discoverable `test_*.py` modules with `test_*` functions. There is no pytest discovery configuration in `opencode/pyproject.toml` (or a root-level pytest configuration), and no CI workflow was present in the inspected tree. Running `pytest -q` at the repository root returned **“no tests ran” (exit code 5)**.

The scripts do contain useful scenario checks when invoked manually. In this pass, `check_distillate_audit.py`, `check_distillate_extract.py`, `check_distillate_pipeline.py`, `check_inbox_status.py`, and `check_plan_identity.py` passed against both host trees. `check_plan_context.py` was unstable and reported `QUEUED_STALE`; a repeated `check_statement_capture.py` invocation timed out. `compileall` and `node --check opencode/index.js` passed.

**Recommended correction:**

- Convert scenario scripts into pytest tests, or add pytest wrappers that call explicit check functions and assert results.
- Add a CI job that runs pytest, compile checks, Node syntax checks, package build, and the source/host-tree hash parity check.
- Keep slow E2E tests in a separate CI job, but ensure the default test command cannot silently run zero tests.

### DOM-009 — A machine-local OpenCode config is present in the source archive

**Severity: P2 — portability and accidental disclosure.**  
**Location:** `.opencode/opencode.json`; `.gitignore`.

The uploaded archive contains `.opencode/opencode.json` with absolute Windows paths to the developer's Python environment, project checkout, and local plugin directories. The root `.gitignore` does not exclude this file. It will not work on another machine and may disclose local filesystem layout if committed or distributed.

**Recommended correction:**

- Add `.opencode/opencode.json` to `.gitignore`.
- Keep only a sanitized `.opencode/opencode.json.example` with placeholders or portable variables.
- Add a packaging check that rejects absolute developer-specific paths in distributed archives.

### DOM-010 — The current engine is simulation-grade, not production-authenticated

**Severity: Release gate / scope limitation, not a defect against the stated prototype scope.**  
**Location:** `opencode/mockup/ports.py:1,24-38`; `server.py:32-39,520-567`; `admission.py:294-297`.

The code itself identifies `fixture_context` as trusted launcher fixture identities, explicitly “Not production authentication” (`ports.py:1`). The product profile maps `prod` to `lite`, but `server.py` describes the evidence integrations as simulated. Simulation is on by default; `--no-simulation` is a fail-closed mode, and `Service.capability()` refuses capabilities when simulation is false. Thus `--no-simulation` is not a production backend. It is a disabled/closed mode.

Consequences:

- `principal` and role are launch-time labels, not credentials or proof of a human identity.
- `by='user'` is recorded but not authenticated (also documented in `NOT_DONE.md`).
- independent review does not yet have a genuine external reviewer identity/integration.
- OMH/Git evidence/delivery targets are fixtures, not live services.

**Recommended correction:** keep the product explicitly labelled experimental/simulation-grade until a real identity provider, authenticated principal-to-role mapping, independent reviewer boundary, and real external adapters exist. Do not use the `prod` alias as evidence of production security. Add a production-mode acceptance test only after those services are implemented; fail closed if identity assertions cannot be verified.

---

## Additional limitations confirmed in the code/documentation

These are not newly discovered bugs, but they materially constrain the product:

1. **No external trust anchor for the ledger head.** `verify_chain()` explicitly says a complete chain can be recomputed from scratch because there is no external anchor yet (`admission.py:92-106`). Hash chaining detects some edits against the retained chain; it does not by itself authenticate the history against an attacker who can rewrite the entire database.
2. **No compaction/garbage collection.** The append-only ledger grows over time; archive state does not reduce database size (`NOT_DONE.md:48-49`).
3. **Single-project server model.** `OPENCODE_PROJECT_DIR` selects one project; switching projects requires a server restart (`NOT_DONE.md:50-51`).
4. **Capture is marker/stem-based, not semantic.** Paraphrases without marker phrases can be missed (`NOT_DONE.md:55-60`).
5. **Per-session capture cap is not enforced** (`NOT_DONE.md:75-78`).
6. **Variant conflict has no convergence operation** in the current distillate slice (`NOT_DONE.md:90-93`).
7. **Claude Code was not live-tested** in the authoring workspace; the documentation says only structural validation was done (`NOT_DONE.md:30-34`). macOS/Linux were not tested (`NOT_DONE.md:27-29`).

These should remain explicit product constraints until closed by implementation and E2E evidence.

## Prioritized remediation plan

### R0 — Stop correctness and isolation failures

1. Fix DOM-001: replace mtime-vs-ingest-time stale logic with persisted source digest/revision semantics.
2. Fix DOM-002: include discussion digest; mark consumed only after successful hook result; retry failures.
3. Fix DOM-003: project-scope plan files and sidecar stamps; add a two-project adversarial test.
4. Fix DOM-004 and DOM-005: remove synchronous child-process/provider calls from event loops; enforce bounded async work.

### R1 — Make failures typed and testable

5. Fix DOM-007 with strict runtime validation and deterministic fallback.
6. Fix DOM-008 so `pytest -q` runs a real test suite and CI is mandatory.

### R2 — Make release artifacts reliable

7. Fix DOM-006 with complete module synchronization and SHA-256 parity gates.
8. Fix DOM-009 by excluding machine-local config and adding an archive sanitation check.

### R3 — Define the production boundary

9. Keep simulation and production modes distinct in naming, interfaces, and documentation.
10. Implement real authentication/authorization, independent reviewer credentials, external trust anchors, and real OMH/Git adapters before claiming production readiness.

## Acceptance tests required before closing this audit

| Area | Required regression test |
|---|---|
| Plan freshness | Same plan file + later discussion after >1 s → `PLAN_UNCHANGED`, contexts updated |
| Hook idempotency | Failed Python hook is retried on next context event with same plan digest |
| Discussion dedupe | Changed messages + unchanged plan text → context update is ingested |
| Project isolation | Two projects sharing default plan directory cannot ingest each other's plans |
| Event-loop responsiveness | Slow hook process does not block unrelated OpenCode callbacks |
| MCP responsiveness | Slow model provider does not block independent MCP read calls |
| Provider schema | Malformed nested fields produce typed failure or deterministic fallback, never raw `AttributeError` |
| Test discovery | `pytest -q` collects and executes nonzero tests |
| Sync integrity | Every runtime module hash matches upstream, Claude, OpenCode, and built package |
| Identity boundary | Forged principal/by-user values cannot satisfy production authentication |
| Ledger trust | Tampering and whole-chain rewrite are detected against an external checkpoint |

## Audit conclusion

The core idea and several domain mechanisms are worth continuing: append-only claims, explicit versions, plan task identities, a hash-chained event log, and submit/review/admit separation are meaningful building blocks. The main weaknesses found are not cosmetic. The OpenCode adapter can lose context updates, can suppress retries, may select a plan from the wrong project, and blocks its host while waiting for Python. The MCP server has a similar blocking boundary around long provider calls. The current test entry point does not run the tests it appears to own.

**Recommended next implementation order:** DOM-001 → DOM-002 → DOM-003 → DOM-004/005 → DOM-007 → DOM-008, with regression tests added alongside each fix. Do not expand features until those invariants hold.
