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


# Part II — Expanded scope review: README contract vs actual code

**Purpose of this extension:** assess the full product boundary implied by the root README and the host README files, then compare each promise with the implementation in the uploaded snapshot. This section supplements (does not replace) DOM-001…DOM-010 above.

**Evidence classes used below**

- **Implemented:** present in the uploaded 0.2.4 source and wired into the default host path.
- **Partial / constrained:** present, but bounded by documented heuristics, single-owner assumptions, launch configuration, or missing lifecycle operations.
- **Design only:** described in an approved spec or plan, but not in the audited runtime.
- **Not implemented:** explicitly listed as missing or absent from the inspected source.

This is a source audit of the supplied ZIP, not an audit of a live installed copy. The root archive does not contain `dist/`; generated release artifacts and live Claude Code/macOS/Linux behaviour therefore remain outside the evidence available here.

## II.1 Revised overall assessment

The README frames DOM as **long-term project memory for AI coding agents**. The code supports a narrower and more precise product definition:

> A local, project-scoped state and evidence ledger for coding-agent workflows, with task-plan ingestion, typed/versioned claims, deterministic statement capture, bounded context retrieval, and MCP/hook adapters. The current product is a local single-owner experimental runtime, not a generally authenticated multi-agent knowledge service.

That narrower formulation is not a downgrade. It describes what the implementation can currently defend. The system has real domain structure: task/branch identities, claim types, versions, review records, event chaining, reconciliation, retrieval by text/metadata, and plan-context properties. The risk is that some README terms (“automatically”, “provenance”, “identity”, “everything”, “auditable”, “facts are findable”, “prod”) invite stronger interpretations than the current code guarantees.

The main architectural tension is now clear: DOM is simultaneously trying to be a **project-state memory**, a **claim/evidence ledger**, a **plan/task projection**, and a **host integration layer**. Those are related, but each has a distinct correctness boundary. The code should make those boundaries explicit rather than treating every stored string, task property, or digest as equivalent evidence.

## II.2 Scope matrix: what the README implies and what the code actually does

| README / product concept | Evidence in code | Actual boundary | Audit conclusion |
|---|---|---|---|
| Long-term project memory | Project DB under `.dom-memory`; typed claims, plan tasks, versions, event history | Memory is project-scoped, not a separate database per session; session is attribution metadata | Implemented, but README should say project memory, not imply isolated session memories |
| Automatic startup on first task | `plan_check_hook.py:41-45,57-67` starts on first non-empty prompt and stores it verbatim | This auto-creates the project store and root request; it does not mean every conversational plan is captured automatically | Implemented with a narrower trigger |
| Plan becomes a claim tree | Plan ingestion and plan task/branch projections | OpenCode reads a fresh Markdown plan file from its plan directory; a plan existing only in chat requires manual `dom_plan_ingest` | Partial; the README needs a visible caveat |
| Context from plan discussion | `index.js:115-139`, `plan_context.py` | Last 80 user/assistant text messages, bounded by 24,000 chars; lexical title/body token matching; no tool-result ingestion and no semantic paraphrase matching | Partial; deterministic extractive context, not full conversation understanding |
| Decisions/findings carry provenance, identity and dates | `claim_entry.py:135-181` creates typed metadata and defaults | Metadata is mostly declared or derived from submitted text; it does not authenticate the actor or fetch/verify referenced repository/artifact/source | Partial; call it provenance metadata, not verified provenance |
| Hash-chained SQLite ledger | `storage.py:75-89` stores core rows/events; `admission.py:92-106` verifies event chain | Hash-chain is an integrity signal over the event sequence, not a cryptographic identity or external trust anchor; operational inbox/log/stamp files live beside the DB | Partial; “everything lives in ledger” is too broad |
| Reads are read-only / writes keep chain intact | Claim query paths call integrity gate; event writes preserve chain | Some operational projections/cursors and sidecar workflow state are outside the event chain; complete chain rewrite is not independently anchored | Partial; clarify what is protected |
| Facts are findable | `claim_entry.py:1113-1178` | `dom_find` uses case-folded literal substring search in body and serialized metadata/anatomy, plus filters | Implemented lexical retrieval; not semantic search (consistent with “not RAG”) |
| Audit trail | Event/review/transaction chain; snapshots | Hash chain helps detect local inconsistency, but cannot by itself prove authorship or resist a coordinated rewrite of the whole DB | Partial; auditability needs precise threat model |
| Review policy auto/manual/independent | `server.py`, `admission.py`, `claim_entry.py` | Default launcher starts `prod`, server maps `prod` to `lite`; auto is default, manual is candidate/accept, independent relies on a distinct configured principal label/root, not authenticated reviewer credentials | Partial; independent is logical separation, not an identity assurance boundary |
| Two hosts, one engine | Duplicate `claude/` and `opencode/` trees; sync script | Current trees were aligned in this snapshot, but sync allowlist omits `distillate.py`, `plan_context.py`, and `runlog.py` | Architecture promise is not protected by the sync mechanism |
| Semantic distillate / audit | 0.2.4 `distillate.py` V1–V8; a 0.2.5 approved design brief exists | 0.2.5 warrant and `action='audit'` are not in the 0.2.4 runtime | Design only; do not expose as a current capability |
| Production-ready service | Launcher argument is named `prod` | `prod` is an alias for `lite`; evidence delivery is simulated; `ports.py` explicitly says fixture identities are not production authentication | Name is misleading if read as production assurance |

### What is genuinely implemented and worth preserving

1. **Typed claims and versioned records.** `quote`, `decision`, `formula`, `code`, `data`, `concept`, and `text` are distinct content types with type-specific metadata requirements (`claim_entry.py:27-69,135-181`). This is a good foundation for more rigorous evidence handling.
2. **Plan task identity and branch projection.** A plan is more than a text blob: task identities, versions, task-to-branch bindings, status and context properties exist. The identity rule and its limitations are documented in `docs/plan-identity.md`.
3. **Deterministic statement capture and distillate lifecycle.** The `show → propose → validate → accept` chain, immutable source quote, anchors and V1–V8 checks are substantive implemented features. They should be described as deterministic structural/grounding checks, not semantic truth verification.
4. **Explicit review/admission concepts.** Candidate, review and admission are separate concepts in the domain, even though the default lite product has a simplified local-owner path.
5. **Read-only lookup and provenance context.** `dom_find`, `dom_context`, `dom_trace`, `dom_diff`, `dom_recall` and plan-tree methods offer useful navigation over the stored project state. Their retrieval semantics and trust limits should be stated precisely.

### What is not a defensible current promise

- Automatic capture of every plan discussed in a conversation, regardless of whether the host writes a plan file.
- Semantically complete capture of decisions, paraphrases, tool results, or implicit project knowledge.
- External verification that a repository path, commit, source URL or data artifact actually matches the claim metadata.
- Authentication of “user”, author, reviewer or independent principal identities.
- Protection against a privileged actor who can rewrite the entire SQLite database and replace its local hash chain.
- A production reviewer service, UI, multi-project server, or real OMH/Git delivery.
- Implementation of the 0.2.5 warrant + per-distillate audit design in version 0.2.4.

## II.3 New scope findings

### DOM-011 — “Automatic plan memory” is broader in the README than in the host adapter

**Severity: P2 — product-contract mismatch / missing context.**  
**Locations:** `README.md:7-13,23-36,67-68`; `NOT_DONE.md` section “Workflows that do not work yet”; `opencode/README.md:21-30`; `opencode/index.js:69-89,115-139,158-170`.

The first non-empty prompt can automatically create the project store and be saved verbatim as the root request. That is not the same as automatically ingesting every plan or decision from the conversation. The OpenCode adapter selects the newest sufficiently fresh Markdown file in a default global `~/.opencode/plan` directory. If a plan exists only in chat and no plan file was written, `NOT_DONE.md` explicitly requires manual `dom_plan_ingest`.

The context passed with a plan is also bounded: the adapter extracts user/assistant text only, keeps at most 80 messages and 24,000 characters, and excludes tool calls/results. The Python context builder then performs lexical matching against task titles/body words. This is reproducible, but it is not a complete transcript-to-plan semantic pass.

**Risk:** users may assume that a decision discussed in the conversation is safely represented in DOM merely because the project database started automatically. Missing plan-file creation, tool output, paraphrase or discussion outside the retained tail can silently leave the project state incomplete.

**Correction:** change README wording to distinguish `automatic project-store bootstrap` from `plan-file ingestion` and `statement capture`. Document the exact host trigger, fallback/manual command and context budget. Add an explicit “not captured automatically” section for tool results, chat-only plans, and paraphrases outside the marker pack.

### DOM-012 — “Provenance” metadata does not mean external source verification

**Severity: P1 for trust-sensitive uses; P2 for ordinary project notes.**  
**Locations:** `opencode/mockup/claim_entry.py:27-69,114-181`; `NOT_DONE.md` (`by=user` declared, not authenticated); `opencode/mockup/ports.py:1,24-38`.

The typed claim model is real, but the origin metadata is not an external attestation system. Examples from `build_metadata()`:

- `quote.source_ref` is supplied by the caller; the source is not fetched and compared against the quote.
- `code.repository_ref` and `relative_path` are supplied values. The default `snapshot_digest` is derived from the claim body itself (`_derived('code', ...)`), not from reading the referenced source file; `dirty` defaults to `False` without a live repository-state check.
- `data.artifact_ref` is supplied, and a default artifact digest is derived from the submitted body, not from opening and hashing the external artifact.
- `decision.attribution` may default to `unattributed`; `by='user'` and principal values are labels from the launcher, not authenticated identities.

This is useful **claim metadata and local content fingerprinting**, but it does not prove that a linked source exists, that the cited commit contains the stated code, that the artifact bytes match the digest, or that the named actor is who they claim to be.

**Risk:** downstream agents or humans may interpret an apparently complete provenance object as verified evidence. A false source reference can look as structurally complete as a verified one.

**Correction:** split provenance fields into `declared_reference`, `observed_snapshot`, and `verified_attestation` (or equivalent). Mark each value with `verification_status` and verifier/time. Do not default `dirty=False` unless the repository state was actually queried. For code/data claims, add an optional adapter that opens the reference and computes the digest from the referenced artifact; until then, render the digest as `claim_body_digest`, not `source_snapshot_digest` / `artifact_digest` if those names imply an external object hash.

### DOM-013 — “Everything lives in a hash-chained SQLite ledger” is not literally true

**Severity: P2 — integrity boundary is underspecified.**  
**Locations:** `README.md:14-16`; `opencode/mockup/storage.py:75-94`; `opencode/mockup/watcher.py:154-213`; `opencode/hooks/plan_hook.py:300-319`; `opencode/README.md:35-40`; `opencode/mockup/admission.py:92-106`.

The core event stream and core records are stored in SQLite. But the live workflow also uses filesystem state outside the event chain: plan inbox jobs, `done/` and `failed/` result files, `watcher.log`, and `.dom.json` consumption stamps beside plan files. The schema itself also distinguishes immutable core tables from mutable sync/projection state (`plan_projection_state` is explicitly a mutable sync cursor). The event hash-chain is verified locally, while the existing audit notes that a complete chain can be recomputed because there is no external trust anchor.

**Risk:** users may assume that all state affecting ingestion/retry/consumption is covered by the SQLite chain. It is not. Editing or losing sidecars can change operational behaviour without appearing as a ledger event.

**Correction:** document three persistence classes separately: (1) immutable/event-ledger data; (2) mutable projections/cursors; (3) operational sidecars and logs. Add sidecar checksums or ledger events for durable state transitions that affect whether a plan is considered consumed. If integrity against privileged local rewrite is a requirement, anchor periodic ledger heads outside the same writable project directory (signed checkpoint or remote append-only store).

### DOM-014 — `dom_find` is literal text search, not semantic retrieval

**Severity: P2 — retrieval expectation / recall limitation.**  
**Location:** `opencode/mockup/claim_entry.py:1113-1178`; `README.md:31-38`; `NOT_DONE.md` known rough edges.

The search uses a case-folded query substring against claim text and selected serialized metadata/anatomy fields. Additional type, branch, task and keyword filters are available. There is no embedding index, fuzzy search, synonym expansion, query rewriting, or semantic matching in this path.

The README correctly says DOM is not a general-purpose RAG, but “facts are findable” should be scoped to literal text/metadata lookup. A query that paraphrases the claim can return no match even when the relevant claim exists.

**Correction:** rename/document this as exact lexical retrieval (or add a `match_mode` contract). If semantic retrieval is later added, keep it as a separate optional index and preserve deterministic exact lookup as the auditable fallback. Add tests for exact match, normalization, paraphrase miss, language/inflection miss, and archived-version filtering.

### DOM-015 — Verbatim prompt capture creates a privacy and repository-hygiene risk

**Severity: P1 if prompts may contain credentials or confidential material; otherwise P2.**  
**Locations:** `README.md:14-16,67-68`; `opencode/hooks/plan_check_hook.py:41-45,57-67`; `NOT_DONE.md` per-session and capture notes.

The first request is explicitly stored verbatim as the project root claim. Captured statements can also retain source quotes. The database lives under the project directory, and the README says users may commit or ignore `.dom-memory` as they choose. There is no inspected redaction, secret scanning, per-field retention, or encryption layer that makes arbitrary prompt content safe to commit.

**Risk:** users can accidentally commit API tokens, proprietary source excerpts, customer identifiers, internal URLs or other confidential prompt content. The fact that the data is in SQLite rather than Markdown does not reduce its sensitivity.

**Correction:** default `.dom-memory/` to `.gitignore` in generated project setup; require an explicit opt-in to commit it. Add a warning before verbatim capture, a configurable redaction hook for known secret patterns, and a documented deletion/retention/export procedure. Do not claim encryption or secret safety unless implemented and tested.

### DOM-016 — Root-title-based plan identity cannot distinguish a new plan with the same root title

**Severity: P2 — planning model limitation.**  
**Locations:** `docs/plan-identity.md`; `NOT_DONE.md` known rough edges; plan ingestion code and checks.

The current identity rule uses the root plan item as the plan identity. Renaming the root starts a new plan; keeping the same root title means the import is interpreted as a revision of the existing plan. Consequently, a genuinely new plan that reuses the same root title is not expressible without a future explicit identity override/`new_plan` mechanism. This is documented in `docs/plan-identity.md` and `NOT_DONE.md`, but is not surfaced in the root README's plan promise.

**Risk:** historical plan branches may be merged into the wrong logical project plan when a team intentionally starts a new initiative with the same title.

**Correction:** add an immutable `plan_id` or explicit `new_plan` operation, carry it through plan-file metadata and sidecar stamps, and treat title as a mutable display label. Add a migration path so current root-title identity remains readable while newly created plans receive explicit IDs.

### DOM-017 — The 0.2.5 semantic-bridge design is not implemented in the audited 0.2.4 code

**Severity: P2 — roadmap/code drift.**  
**Locations:** `docs/superpowers/specs/2026-11-19-semantic-bridge-0.2.5.md:1-27,30-42,99-117`; `docs/superpowers/plans/2026-11-19-semantic-bridge-0.2.5.md`; `opencode/mockup/distillate.py:464,1361-1380`; `opencode/mockup/claim_entry.py:1609-1624`; `VERSION` files.

The spec is explicitly marked “approved design brief” for 0.2.5 and describes a required `warrant` field for `propose` plus `dom_distillate(action='audit')`. The inspected 0.2.4 runtime does not expose that contract:

- `DISTILLATE_ACTIONS` contains `show`, `propose`, `validate`, `accept`, `withdraw`, `dispute`, `resolve`; no `audit`.
- The `distillate()` function signature has no `warrant` argument.
- The tool schema has no `warrant` argument and advertises no `audit` action.
- Version metadata still reports 0.2.4 in the root and host package metadata.

There is an existing `check_distillate_audit.py`, but it tests behavioural checks of the 0.2.4 distillate pipeline; its name must not be confused with the new 0.2.5 read-only `action='audit'` described in the spec.

**Important semantic boundary:** even the approved 0.2.5 design explicitly says the runtime does not judge semantic truth. A warrant is a required agent-authored explanation, stored and bound to the review; it is not an independently evaluated proof that the anchors entail the candidate.

**Correction:** keep the 0.2.5 feature labelled planned until the implementation, DTO projection, tool schema, both host trees, tests, `NOT_DONE.md`, version files and packaged artifacts are all updated. In the README, distinguish “implemented in 0.2.4” from “planned for 0.2.5”. Avoid describing the warrant/audit mechanism as semantic validation.

### DOM-018 — The default product profile is named `prod` but resolves to local `lite`

**Severity: P1 as a naming/trust-boundary issue; not a defect if the alias is intentionally internal.**  
**Locations:** `opencode/scripts/dom_server.py:23-32`; `opencode/mockup/server.py:29-39,520-567`; `opencode/mockup/ports.py:1,24-38`; `opencode/mockup/admission.py:294-297`.

The host launcher always passes `--profile prod`. The server maps `prod` to `lite` at startup. The code comments describe `prod` as an alias for the current product's lite profile and `lab` as the older strict laboratory stand. In lite, the default is a local owner identity; manual/independent modes use candidate/review behaviour and configured principals. The data model can distinguish principal labels/roots, but the identity source is launch configuration, not authentication. External OMH/Git targets remain simulated, and `--no-simulation` fails closed rather than enabling a real backend.

The lite API tool list is generated from `TOOL_DOCS`; some operations such as `dom_candidate`, `dom_review` and `dom_admit` are still present there. Therefore it would be inaccurate to say that all strict-named methods are absent from lite. The real difference is the **profile contract and capability model**, not simply the tool names.

**Risk:** readers may interpret `prod` as a production security mode. It is not. The current name obscures the fact that the deployed default remains local/simulation-grade and relies on trusted local launch configuration.

**Correction:** expose an unambiguous name such as `local` / `project` for the lite product profile, reserve `prod` for a future authenticated profile, and make launch logs/tool instructions display the resolved profile. If renaming is breaking, retain `prod` only as a deprecated alias and say explicitly in README that it resolves to local lite, not production-authenticated mode.

### DOM-019 — “One engine” is not fully enforced by the synchronization script

**Severity: P2 — future host drift risk.**  
**Locations:** `README.md:40-50,106-118`; `tools/sync_from_upstream.py:24-26,39-53`.

The README and sync script describe a single upstream engine mirrored into both host trees. The sync allowlist currently omits `distillate.py`, `plan_context.py`, and `runlog.py`, even though those modules are imported by, or participate in, the runtime. The current Claude/OpenCode trees are byte-aligned in the uploaded snapshot, so this is a **latent drift defect**, not evidence that the two copies currently differ.

**Risk:** a future upstream change to one of the omitted modules will not be propagated by the documented sync command. The mirror can silently become stale while the sync command exits successfully.

**Correction:** derive the module manifest from the upstream package or maintain one explicit complete manifest with a test that compares every runtime `.py` module in upstream, Claude and OpenCode trees. Make the sync fail if an imported runtime module is missing from the manifest. Add a SHA-256 parity test after sync and after ZIP packaging.

### DOM-020 — The root README advertises a broader test/release surface than the archive demonstrates

**Severity: P2 — release reproducibility and documentation drift.**  
**Locations:** `README.md:70-103,106-120`; `NOT_DONE.md` sections “Release / packaging” and “Testing”; supplied archive structure.

The root README's repository tree lists `dist/` ready-made archives and shows four principal self-check scripts. In the supplied ZIP there is no `dist/` directory. The maintainer commands can generate artifacts, but the uploaded snapshot itself is not a release bundle. In addition, the test directory contains more standalone `check_*.py` scripts than are shown in the root tree; the default `pytest -q` discovery still collects none of them, as recorded in DOM-008.

**Risk:** a consumer may mistake a source snapshot for a tested, ready-to-install release and may not know which self-checks are expected before packaging.

**Correction:** distinguish “source checkout” from “release bundle”; label `dist/` as generated output rather than guaranteed repository content. Document the complete supported test command list and provide one canonical runner (or configure pytest discovery). A release job should generate archives, install each archive into a clean fixture, run host-free smoke tests, compare the packaged engine hashes, and emit checksums.

## II.4 Proposed README boundary text

The following is a proposed replacement/expansion for the high-level contract. It is intentionally more conservative than the current wording and can be adapted directly into `README.md`.

```markdown
## What DOM currently is

DOM is a local, project-scoped memory and state ledger for AI coding-agent
workflows. It stores a project's initial request, ingested plan tasks,
versioned typed claims, review records and event history in a SQLite database
under `.dom-memory/`.

The current runtime is experimental and local single-owner by default. It is
not a general conversation-memory exporter, semantic RAG system, authenticated
multi-agent service, or production evidence repository.

## What is captured automatically

The first non-empty project prompt can initialize the project store and is
recorded verbatim as the root request. OpenCode plan ingestion is driven by a
fresh Markdown plan file in the configured plan directory. A plan that exists
only in chat and has not been written to a plan file must be ingested with
`dom_plan_ingest`.

Plan discussion context is bounded to recent user/assistant text and matched
to task titles/body using deterministic lexical rules. Tool results and
semantic paraphrases are not guaranteed to be captured. Statement capture is
marker/rule-based and may miss paraphrases unless explicitly requested.

## Claims, provenance and retrieval

Claims have typed metadata and version history. Source references, repository
paths, artifact references, attribution and principal names are recorded as
metadata; unless a verifier is explicitly shown, they are not proof that an
external source, commit, artifact or human identity has been independently
verified.

`dom_find` performs exact lexical substring lookup over claim text and selected
metadata. DOM does not provide general semantic/vector retrieval in this
version.

## Storage and trust

The SQLite event history is hash-chained and checked by the runtime. This
protects the local event sequence against some forms of accidental or partial
mutation; it is not a signature, external timestamp, authenticated authorship,
or protection against a privileged rewrite of the entire database. Plan inbox
jobs, watcher logs and plan-consumption sidecars are operational files outside
the SQLite event chain.

The first request and selected captured statements may be stored verbatim.
Treat `.dom-memory/` as potentially sensitive project data. Add it to
`.gitignore` by default unless committing it is an intentional, reviewed choice.

## Review and host profile

The default host launcher resolves to the local `lite` product profile. Review
modes can gate candidate admission, but principal labels are supplied by local
launch configuration and are not authenticated identities. `independent`
therefore means a distinct configured principal/root in this experimental
runtime, not a production identity-provider boundary.

OMH/Git delivery adapters remain simulated. Claude Code live behaviour and
macOS/Linux support must be treated according to the current `NOT_DONE.md`
verification matrix.
```

## II.5 Recommended target architecture after the boundary expansion

The current implementation would benefit from making four bounded planes explicit. This is an architectural direction, not a claim that these modules already exist as separate packages.

### A. Evidence plane

Responsibilities: source objects, immutable source snapshots, file/commit/artifact resolvers, observed digests, source locators, and external attestations. It must distinguish the original quote/body from a hash of the external object. A claim must be able to say “reference declared, not fetched”, “snapshot fetched”, or “signature verified”.

### B. Knowledge plane

Responsibilities: typed claims, decision records, assumptions, modality/negation, temporal validity, supersession, conflicts, and explicit evidence links. It should not infer truth from admission status. `accepted` should mean “accepted into this project's memory under this policy”, not “factually true”.

### C. Project-state plane

Responsibilities: plan identity, task identity, branch/task mapping, execution status, current projection, context snapshots and plan revisions. Plan IDs should be explicit and independent of the visible root title. Plan source freshness should be bound to content digest/revision, not inferred from comparing unrelated clocks.

### D. Agent/host plane

Responsibilities: Claude/OpenCode event adapters, MCP protocol, async execution, context budgeting, retry policy, project scoping and user-visible diagnostics. Adapters should be thin and should not be able to mutate trust metadata beyond what the core contract allows.

Cross-cutting controls:

- authenticated principal-to-role mapping before calling a review “independent”;
- project/workspace identity on every plan file, queue item and consumption stamp;
- explicit `capture_status` and `source_status` so missing context is visible;
- asynchronous subprocess/provider execution with deadlines and cancellation;
- append-only checkpoints for workflow sidecars that affect durable state;
- retention/redaction policy for verbatim prompts and source excerpts;
- one generated engine manifest and hash-based parity checks across both host trees and release archives.

## II.6 Revised priority order

This order combines the original implementation defects with the newly surfaced scope risks.

| Order | Item | Why this order |
|---|---|---|
| R0.1 | DOM-001 stale-plan freshness | Prevents false rejection/queueing of a valid unchanged plan |
| R0.2 | DOM-002 discussion digest and retry state | Prevents silent loss of discussion-derived context |
| R0.3 | DOM-003 project-scoped plan selection/stamps | Prevents cross-project memory contamination |
| R0.4 | DOM-004/005 async hook and MCP execution | Prevents host/server stalls under slow child/provider calls |
| R1.1 | DOM-012 evidence/provenance semantics | Prevents metadata from being mistaken for verified evidence |
| R1.2 | DOM-015 data sensitivity / redaction defaults | Prevents accidental persistence/commit of secrets or confidential prompts |
| R1.3 | DOM-018 profile naming and review trust boundary | Prevents the `prod` alias from being mistaken for production authentication |
| R1.4 | DOM-007 malformed provider schema handling | Converts provider failures into typed, recoverable paths |
| R2.1 | DOM-006/019 complete sync manifest and parity | Prevents future host-engine drift |
| R2.2 | DOM-016 explicit plan IDs | Removes root-title ambiguity from plan identity |
| R2.3 | DOM-013 sidecar/ledger integrity model | Makes operational state and audit scope explicit |
| R2.4 | DOM-014 precise search contract | Makes retrieval recall limits observable and testable |
| R3.1 | DOM-008 test discovery + CI | Makes the regression suite a repeatable release gate |
| R3.2 | DOM-017 0.2.5 implementation/version alignment | Prevents design docs from being mistaken for shipped behavior |
| R3.3 | DOM-020 reproducible release packaging | Ensures published artifacts correspond to tested source |

## II.7 Acceptance criteria for the expanded scope

| Contract | Testable acceptance criterion |
|---|---|
| Plan capture | A plan-file update and a discussion-only update both produce explicit statuses; a chat-only plan is visibly not captured until explicitly ingested |
| Context completeness | The adapter reports message/character truncation and the number of skipped tool messages; lexical misses are distinguishable from no discussion |
| Project isolation | Every plan, queue item and stamp carries project identity; two projects using the same global plan directory cannot consume one another's plan |
| Evidence verification | `code`/`data` claims distinguish declared reference from fetched snapshot and independently verified digest; `dirty=False` is never fabricated |
| Attribution | “user” and “independent reviewer” labels are not accepted as authenticated identity unless the configured identity mechanism verifies them |
| Ledger integrity | A test demonstrates which DB tables/events are in the chain; sidecar corruption is detectable or explicitly outside the integrity guarantee; periodic head checkpoints are anchored externally if tamper evidence is claimed |
| Retrieval | Exact match, metadata match, paraphrase miss and unsupported language cases have explicit tests/statuses |
| Privacy | First-prompt capture warning, default `.gitignore`, redaction tests and documented retention/export/delete behaviour |
| Plan identity | Two new plans with the same root title receive distinct explicit `plan_id` values; rename remains a rename, not a new identity |
| Semantic bridge | `warrant` and `audit` are exposed only when implemented in both engines, DTO, MCP schema, tests and packaged version; tests verify audit read-only behaviour |
| Host responsiveness | Slow hook/provider call does not block unrelated host callbacks or MCP reads; timeout/cancellation is observable and retryable |
| Release parity | Every imported runtime module is in the sync manifest; source, Claude tree, OpenCode tree and release archives match by SHA-256 |

## II.8 Final expanded conclusion

The project has moved beyond a simple note-taking plugin: the code contains the beginnings of a structured project-state ledger. The strongest parts are the typed claim model, plan/task projection, claim versions, explicit review/admission model, deterministic distillate pipeline, and local event-chain integrity checks.

The weakness is not primarily “too little AI”. It is that **the product boundary is currently wider than its guarantees**. Some metadata looks like verified evidence without verifying the referenced object; some automatic capture is actually conditional on host plan-file behaviour; some audit state lives outside the event chain; and `prod` is an alias for a local lite mode rather than an authenticated production environment. The main path to maturity is therefore stronger contracts and explicit states, not immediately adding embeddings or an LLM to every stage.

Recommended next objective: **DOM 0.3 should establish trustworthy project-state semantics** — explicit plan identity and project scoping; evidence references versus verified evidence; capture completeness/status; durable provenance; async host boundaries; privacy defaults; and deterministic build/test parity. Only after those contracts hold should the project expand into multi-agent review, semantic retrieval, or external knowledge integrations.

No source files were modified in this audit. The findings above describe the supplied 0.2.4 snapshot and the 0.2.5 design documents present in that snapshot.
