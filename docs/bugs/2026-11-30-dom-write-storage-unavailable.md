# BUG: dom-memory MCP write path returns STORAGE_UNAVAILABLE while reads work and the ledger DB is healthy

## Summary
`dom_claim` / `dom_annotate` (write tools) via the MCP surface always return
`STORAGE_UNAVAILABLE` (generic `SQLITE_ERROR`, real message discarded). Read
tools (`dom_describe`, `dom_find`, `dom_plan_status`) work. The DB file is
healthy and directly writable; the same `Service.claim()` Python path succeeds
in-process with `CLAIM_ADMITTED`. Root cause (deployment): the serving plugin
copy respawns bound to the session worktree run_dir (not the plugin canonical
ledger), so its write connection targets a db the read path does not serve,
and `admission.storage_error` (admission.py:41-51) maps every non-READONLY
sqlite error (and exceptions without `sqlite_errorcode`) to the generic
`STORAGE_UNAVAILABLE`, dropping the real message.

## Environment
- Windows 11, OpenCode Desktop 2.3.0 + opencode-cli 2.3.0-x64.
- Plugin: `opencode-dom-memory-plugin` (data dir `.dom-memory\main`, db
  `dom.sqlite3`, schema v6, WAL, busy_timeout 5000). Live MCP server after
  respawn runs from the `omh-baseline-dom-mcp` worktree copy
  (`...\omh-baseline-dom-mcp\.claude\worktrees\mcp-llm-server-054018\...\dom_server.py`), not the patched plugin copy.

## Repro
1. Restart OpenCode (plugin MCP respawns bound to the session worktree run_dir,
   e.g. `tidy-panda\.dom-memory\main`, not the plugin canonical ledger).
2. `dom_describe` -> DESCRIBED (read ok).
3. `dom_find branch main query "Cloud.ru Foundation"` -> 0 (server reads its
   own empty bound db, not the canonical 124-claim ledger).
4. `dom_claim {...}` -> `STORAGE_UNAVAILABLE` (3 fresh server generations:
   19:26, 22:17, 22:43 — identical).

## Evidence
- Reads respond; 115 pre-ingest / 0 post-respawn on the bound db; 124 in the
  canonical file after in-process write.
- Direct python `sqlite3` INSERT/CREATE/DROP on canonical db: OK; integrity ok;
  WAL clean; claims 115 -> 124.
- In-process `Service(...).claim(...)` via the plugin's own modules on the same
  file: `CLAIM_ADMITTED` (claim 870dace0-...); idempotency keys unique.
- MCP write retries after kill+respawn and full OpenCode reboot: still
  STORAGE_UNAVAILABLE (not stale-handle: db directly writable; busy_timeout 5000).
- `admission.storage_error` maps BUSY/LOCKED/READONLY/CONSTRAINT and only
  "no such table/column" text to MIGRATION_REQUIRED; everything else (incl.
  exceptions lacking sqlite_errorcode) -> STORAGE_UNAVAILABLE with the message
  dropped. This is the plugin-side defect that hides the true cause.
- >=15 dom.sqlite3 copies sprawl across the harness (plugin, runtime/* copies,
  omh copy, tidy-panda seed, harness global); live server was bound to a copy
  that holds 0/115 claims, not the one it admits into / reads from.

## Expected
Write tools commit to the same ledger the read tools serve; failures return
the real sqlite message; respawn binds `resolve_paths` (OPENCODE_PROJECT_DIR /
DOM_DIRECTORY) to the plugin canonical project consistently.

## Actual
Writes always generic-fail; reads served from a different bound db (0 claims
after respawn; 115/124 in the canonical file).

## Fix applied in this deployment (2026-11-30)
1. `opencode-dom-memory-plugin\opencode\scripts\dom_server.py` launcher patched
   (T-PROJ v2): unconditionally forces OPENCODE_PROJECT_DIR / DOM_DIRECTORY /
   DOM_RUNTIME_ROOT to the plugin canonical project dir unless explicit env is
   already provided. (v1 was conditional on OPENCODE_PROJECT_DIR absence, but
   the harness sets it to the session worktree, so it did not take effect.)
2. Same patched launcher copied over the live omh worktree copy
   (`omh-baseline-dom-mcp\.claude\worktrees\mcp-llm-server-054018\...\dom_server.py`).
3. All stale `dom_server.py` processes killed (0 alive) so respawns load v2.
4. Canonical ledger (124 claims) seeded into the alternate db copies; phantom
   seed in tidy-panda removed.
5. 8 session claims ingested in-process directly into the canonical ledger
   (idempotency keys: gigachat-proxy-20261130-01, cloudru-provider-20261130-01,
   fact-cloudru-key-storage, fact-curl-422, fact-models-public,
   fact-gigachat-toolcall, concept-diagnose, fact-dom-write-diag).

## Verification pending (needs one more OpenCode respawn)
- After respawn with v2 launcher: `dom_find branch main query "Cloud.ru
  Foundation"` -> total > 0 (124), and a fresh idempotent `dom_claim` ->
  CLAIM_ADMITTED.
- If writes still fail after v2 binding: remaining defect is inside the
  respawned omh-copy server's own Store wiring (diff its dom_server.py against
  patched v2); file upstream with this report.

## Files
- Canonical ledger: E:\opencode_harness_portable\projects\opencode-dom-memory-plugin\.dom-memory\main\dom.sqlite3
- Patched launcher v2: ...\opencode-dom-memory-plugin\opencode\scripts\dom_server.py
- Non-urgent backlog plan: ...\opencode-dom-memory-plugin\docs\plan-backlog-nonurgent-20261130.md
- Claims ledger source: ...\tidy-panda\claims-ledger-gigachat-cloudru.md