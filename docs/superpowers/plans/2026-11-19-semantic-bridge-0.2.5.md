# 0.2.5 Semantic Bridge + Audit Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Require a one-sentence warrant on every agent proposal, bind it to the review, and add a read-only per-distillate audit with a frozen gold corpus.

**Architecture:** The runtime stays deterministic and offline. `propose` validates and stores the warrant as an append-only property; `validate` records its digest in the review; `accept` and `show` recompute the binding. `audit` reads the ledger and the stored review only — it never re-runs V1–V8 and never writes.

**Tech Stack:** Python 3, SQLite, the existing `mockup` engine, `public_dto` projection, stdio MCP probe.

**Spec:** [`docs/superpowers/specs/2026-11-19-semantic-bridge-0.2.5.md`](../specs/2026-11-19-semantic-bridge-0.2.5.md)

**Board:** [`docs/kanban/2026-11-20-dom-memory-kanban.md`](../../kanban/2026-11-20-dom-memory-kanban.md) — execution board (blocks, branches, cards, fault probes, live run). The plan remains the source of exact snippets; the board is the source of current status and evidence.

**Baseline:** 0.2.4 at `f60cd84`, `VERSION` 0.2.4, clean working tree except the untracked `.opencode/` runtime state.

## Global Constraints

- No new dependencies; no model, network or randomness in the engine or validator.
- V1–V8 semantics are unchanged; the warrant is a separate form check, not a new gate.
- `warrant` is required on `propose`: one sentence, 1–300 characters after `strip()`, not equal to the candidate after whitespace/case normalization.
- `audit` is read-only: no review/property/claim/event write, no V1–V8 re-run, no accept.
- `ANATOMY_FIELDS` is closed; the warrant is the property `distillate_warrant`, never anatomy.
- Both host trees (`claude/`, `opencode/`) must be byte-identical for shared engine and skill files.
- The gold corpus is exact per case; recall/precision is a printed report, not a threshold.
- `VERSION` 0.2.5 in the root and both trees; dist rebuilt; local install target updated; live MCP verified after a full restart.

## Review Focus

- **A missing warrant in a negative test.** Warrant validation runs before anchors and archived-source checks; a negative anchor/archive test without a warrant will report `PROPOSAL_INVALID(warrant)` and hide the intended refusal. Every `propose` call in tests and corpus steps carries a valid warrant unless the case is explicitly about the warrant refusal.
- **A stale warrant that still looks validated.** `_review_pass` is called by `_state`, `_accept` and `_audit`; a missed call site leaves a changed warrant invisible. `_state` must also require `_review_pass` for the `validated` state, otherwise `show` reports `validated` for a stale review.
- **Audit becoming a second validator.** `_audit` must not call `run_checks`, `_write_property`, `ce.annotate`, `ce.update` or `svc.capability('submit')`. The read-only test counts claims/events before and after.
- **DTO strictness.** Every audit result is projected through `public_dto.project_tool`; the new top-level fields must be optional so `show`/`propose` still project, and `AUDITED` must be in the status tuple.
- **Tree drift.** The engine is duplicated; copy changed files and verify SHA256 before each commit.

**How to use this plan.** Work top to bottom. Every task is RED -> GREEN ->
commit. The engine is duplicated in `claude/` and `opencode/`; edit one tree,
copy the changed file to the other, and verify byte equality before committing.
The tests run the same scenario against both trees, so a one-tree edit fails.

Use the project interpreter for every check:

```powershell
$py = 'E:\opencode_harness_portable\.venv\Scripts\python.exe'
```

Run from the repository root
`E:\opencode_harness_portable\projects\opencode-dom-memory-plugin`.

## Architecture

```
capture (hook)
  └─ source quote + extractive v1 (anchors)
       ├─ show
       ├─ audit                  read-only ledger view, no V1-V8 re-run
       └─ propose(text, anchors, warrant)
            └─ validate (V1-V8, review stores warrant_digest)
                 └─ accept (hard)
                      └─ effective
```

- **Warrant** is agent-side text. The runtime checks presence, length and
  difference from the candidate; it never judges truth.
- **Audit** reads the stored review and ledger only. It does not write, does
  not re-run gates, and does not accept.
- **Gold corpus** is a frozen set of declarative scenarios with exact
  per-case expectations; the aggregate recall/precision is a report, not a
  threshold.
- **Skill v2** is an instruction for the agent, not a runtime gate.

## File map

| File | Change |
|---|---|
| `opencode/mockup/distillate.py` | warrant helpers, propose/validate/accept binding, `_audit`, actions |
| `claude/mockup/distillate.py` | byte-identical copy |
| `opencode/mockup/public_dto.py` | `Finding`, optional audit fields, `AUDITED`, help text |
| `claude/mockup/public_dto.py` | byte-identical copy |
| `opencode/mockup/claim_entry.py` | `TOOL_DOCS['dom_distillate']` |
| `claude/mockup/claim_entry.py` | byte-identical copy |
| `opencode/mockup/server.py` | `LITE_SIGNATURE`, `_handle_distillate` |
| `claude/mockup/server.py` | byte-identical copy |
| `opencode/mockup/admission.py` | `Service.distillate` signature |
| `claude/mockup/admission.py` | byte-identical copy |
| `claude/skills/dom-memory/SKILL.md` | skill v2 |
| `opencode/skills/dom-memory/SKILL.md` | byte-identical copy |
| `tests/check_distillate_pipeline.py` | warrant contract, all propose calls |
| `tests/check_distillate_audit.py` | review binding, audit edges, legacy review |
| `tests/check_statement_capture.py` | show warrant/audit wiring |
| `tests/check_semantic_audit.py` | new gold corpus runner + stdio probe |
| `tests/fixtures/semantic_audit/corpus.jsonl` | new 18 cases |
| `docs/claim-brief.md` | §12.15, §12.16, pipeline, limits, non-goals |
| `NOT_DONE.md` | close 0.2.5 items, add limits |
| `README.md` | version, test list |
| `VERSION`, `claude/VERSION`, `opencode/VERSION`, `claude/.claude-plugin/plugin.json`, `opencode/package.json`, `pyproject.toml` | 0.2.5 |
| `dist/claude/dom-memory.plugin`, `dist/opencode/opencode-dom-memory-0.2.5.zip` | rebuilt |
| local install target | copy + hash verification |

---

## Task 0 — Baseline

Run the existing suite and record the result. Do not change code.

```powershell
$py = 'E:\opencode_harness_portable\.venv\Scripts\python.exe'
& $py -B tests/smoke_cold_start.py
& $py -B tests/check_plan_context.py
& $py -B tests/check_inbox_status.py
& $py -B tests/check_plan_identity.py
& $py -B tests/check_statement_capture.py
& $py -B tests/check_distillate_extract.py
& $py -B tests/check_distillate_pipeline.py
& $py -B tests/check_distillate_audit.py
```

Expected: every check prints PASS (or its documented success line). If a check
is red before any change, stop and report it; do not hide it under 0.2.5.

---

## Task 1 — Warrant contract, storage, show and plumbing

**Goal.** `propose` requires a valid `warrant`; the warrant is stored as
`distillate_warrant`, shown per version, and forwarded through every layer.
This task does **not** bind the warrant to the review yet (Task 2 does).

### 1.1 RED — `tests/check_distillate_pipeline.py`

The scenario is an embedded `SCENARIO` string executed once per tree. Add a
row-count helper next to `prop_count`:

```python
def count_rows(table):
    db = sqlite3.connect(os.path.join(project, '.dom-memory', 'main', 'dom.sqlite3'))
    try:
        return db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
    finally:
        db.close()
```

Add constants after `ANCHORS`:

```python
WARRANT = 'Якоря называют детерминированный слой и проверяемость результата, поэтому сжатие сохраняет оба решения.'
WARRANT2 = 'Те же якоря поддерживают то же решение, но обоснование сформулировано иначе.'
```

Before the first `r1 = svc.distillate('propose', ...)`, add:

```python
# 0. a proposal without a valid warrant is refused before anything is written
claims_before, events_before = count_rows('claims'), count_rows('events')
for bad_warrant in (None, '', '   ', 'x' * 301, COMPRESSED):
    kwargs = {} if bad_warrant is None else {'warrant': bad_warrant}
    r0 = svc.distillate('propose', source=sid, text=COMPRESSED, anchors=ANCHORS, **kwargs)
    if r0.get('status') != 'PROPOSAL_INVALID' or r0.get('field') != 'warrant':
        bad('a proposal with warrant=%r must be PROPOSAL_INVALID(field=warrant): %r'
            % (bad_warrant, r0))
if count_rows('claims') != claims_before or count_rows('events') != events_before:
    bad('a refused proposal must not touch the ledger')
```

Add `warrant=WARRANT` to every existing `svc.distillate('propose', ...)` call
(there are 11 in this file). Then:

- After `r1`, assert the version carries the warrant:

```python
w = r1['versions'][-1].get('warrant') or {}
if w.get('text') != WARRANT or w.get('shape_ok') is not True:
    bad('the warrant must be stored and shown on the version: %r' % w)
```

- After `r2` (the identical retry), add the conflict edge:

```python
# 5b. the same text and anchors with another warrant is a conflict
r2b = svc.distillate('propose', source=sid, text=COMPRESSED, anchors=ANCHORS,
                     warrant=WARRANT2)
if r2b.get('status') != 'PROPOSAL_CONFLICT':
    bad('a different warrant on the same text/anchors must be PROPOSAL_CONFLICT: %r' % r2b)
```

- In the "lost basis_spans" repair block (the `r7` area), assert the retry
  replays the version and the warrant survives:

```python
if (r7['versions'][-1].get('warrant') or {}).get('text') != WARRANT:
    bad('the warrant must survive the anchors repair: %r' % r7['versions'][-1])
```

Update the file docstring: add item 0 "a proposal without a warrant is refused
and writes nothing" and item 5b.

### 1.2 RED — `tests/check_distillate_audit.py`

Add `warrant='...'` to the two `svc.distillate('propose', ...)` calls. The
`review()` helper gets a default warrant:

```python
def review(sid, text, anchors, warrant='Якоря поддерживают сжатие, поэтому кандидат сохраняет решение.'):
    r = svc.distillate('propose', source=sid, text=text, anchors=anchors, warrant=warrant)
```

The archived-source blocked propose at the end must also carry a warrant, or
the refusal will be `PROPOSAL_INVALID(warrant)` instead of
`STATEMENT_NOT_FOUND`. This is intentional contract-first validation; note it
in the test comment.

### 1.3 RED — `tests/check_statement_capture.py`

The existing `show` call (step 9) must see `warrant: null` on the v1:

```python
if shown['versions'][0].get('warrant') is not None:
    print('FAIL[%s]: the extractive v1 must have no warrant: %r'
          % (tree, shown['versions'][0]))
    return False
```

Do **not** add the audit server-wiring check here: `audit` does not exist
until Task 2. It is added in Task 2.1 so this commit stays green. The real
stdio probe is Task 3.

### 1.4 GREEN — `opencode/mockup/distillate.py`

Add next to `DISTILLATE_ACTIONS`:

```python
DISTILLATE_ACTIONS = ('show', 'propose', 'validate', 'accept', 'withdraw', 'dispute', 'resolve')
WARRANT_MAX = 300
```

(Do not add `'audit'` yet; Task 2 does.)

Add after `_record` or near `_same_text`:

```python
def _clean_warrant(warrant, text):
    """The 0.2.5 semantic bridge: a required one-sentence justification.
    Form only -- the runtime never judges whether the sentence is true."""
    Denied = _denied()
    if type(warrant) is not str or not warrant.strip():
        raise Denied('PROPOSAL_INVALID', field='warrant',
                     hint="'warrant' is required: one sentence (1-300 characters) "
                          "explaining why the anchors support the candidate.")
    value = warrant.strip()
    if len(value) > WARRANT_MAX:
        raise Denied('PROPOSAL_INVALID', field='warrant',
                     hint="'warrant' is longer than 300 characters; state the reason in one sentence.")
    if _same_text(value) == _same_text(text):
        raise Denied('PROPOSAL_INVALID', field='warrant',
                     hint="'warrant' must explain the anchors, not repeat the candidate text.")
    return value


def _warrant_value(props):
    """(present, text, digest, ok) for the distillate_warrant property."""
    if 'distillate_warrant' not in props:
        return (False, None, None, False)
    raw = props.get('distillate_warrant')
    if not isinstance(raw, dict) or raw.get('v') != 1:
        return (True, None, None, False)
    text = raw.get('text')
    stored = raw.get('digest')
    ok = (isinstance(text, str) and bool(text.strip())
          and isinstance(stored, str) and stored == digest(text))
    return (True, text if isinstance(text, str) else None,
            stored if isinstance(stored, str) else None, ok)


def _warrant_public(props):
    if 'distillate_warrant' not in props:
        return None
    _present, text, wdigest, ok = _warrant_value(props)
    return {'v': 1, 'text': text, 'digest': wdigest, 'shape_ok': ok}
```

`digest` is already imported from `.dom_contract`.

Update `_public_version`:

```python
def _public_version(c, version, state):
    props = _properties(c, version['claim_id'])
    out = {'claim_id': version['claim_id'], 'version': version['version'], 'state': state,
           'origin': _origin_of(props), 'raw_sha256': version['raw_sha256'], 'text': version['text'],
           'warrant': _warrant_public(props)}
    ...
```

Update `_propose` signature and body:

```python
def _propose(svc, source=None, distillate=None, text=None, anchors=None, warrant=None):
    ...
    if type(text) is not str or not text.strip():
        raise Denied('PROPOSAL_INVALID', field='text', ...)
    warrant = _clean_warrant(warrant, text)
    warrant_value = json.dumps({'v': 1, 'text': warrant, 'digest': digest(warrant)},
                               ensure_ascii=False, sort_keys=True)
    with svc.store.read() as c:
        ...
```

In the same-text branch, replace the immediate `ALREADY_RECORDED` return with:

```python
        if same_text and isinstance(stored, dict):
            supplied = _anchor_quotes(anchors)
            if supplied is not None and supplied == _stored_quotes(stored):
                present, wtext, _wdigest, wok = _warrant_value(props)
                if present and wok and wtext != warrant:
                    raise Denied('PROPOSAL_CONFLICT',
                                 hint='The current version has this text and anchors with another warrant; '
                                      'withdraw it or supply the original warrant.')
                repaired = False
                if not present or not wok:
                    repaired = _write_property(svc, current['claim_id'], 'distillate_warrant',
                                               warrant_value, 'distillate proposal warrant repair')
                    if not repaired:
                        raise Denied('PROPOSAL_INVALID', field='warrant',
                                     hint='The warrant could not be stored; retry propose.')
                return _proposed_answer(svc, source_row['id'], 'ALREADY_RECORDED', repaired=repaired)
            raise Denied('PROPOSAL_CONFLICT', ...)
```

The existing lost-`basis_spans` path is the later `if same_text:` block
(after `resolve_anchors`). It must apply the same warrant rule before it
writes the anchors: if a valid warrant is present with a different text,
raise `PROPOSAL_CONFLICT`; if it is absent or invalid, write
`warrant_value`; then write `basis_spans`. Otherwise a legacy version with
lost anchors could be repaired without a warrant.

After `ce.update` returns `new_id` and after the `basis_spans` write, add:

```python
    if not _write_property(svc, new_id, 'distillate_warrant', warrant_value,
                           'distillate proposal warrant'):
        raise Denied('PROPOSAL_INVALID', field='warrant',
                     hint='The warrant could not be stored; retry propose with the same text and anchors.')
```

Update the `distillate()` dispatcher:

```python
def distillate(svc, action, source=None, distillate=None, text=None, anchors=None,
               by=None, note=None, warrant=None):
    ...
    if action == 'propose':
        return _propose(svc, source, distillate, text, anchors, warrant)
```

### 1.5 GREEN — plumbing

`opencode/mockup/admission.py`:

```python
def distillate(self,action,source=None,distillate=None,text=None,anchors=None,by=None,note=None,warrant=None):
    from . import distillate as distillate_mod
    return distillate_mod.distillate(self,action,source,distillate,text,anchors,by,note,warrant)
```

`opencode/mockup/server.py`:

```python
def _handle_distillate(service, args):
    return service.distillate(args['action'], args.get('source'), args.get('distillate'), args.get('text'),
                              args.get('anchors'), args.get('by'), args.get('note'), args.get('warrant'))
```

and in `LITE_SIGNATURE`:

```python
'dom_distillate': ({'action': str},
                   {'source': str, 'distillate': str, 'text': str, 'anchors': list,
                    'by': str, 'note': str, 'warrant': str}),
```

`opencode/mockup/claim_entry.py` — `TOOL_DOCS['dom_distillate']`:

- `action` description: `'show | propose | validate | accept | withdraw | dispute | resolve.'`
- add `'warrant': _arg('string', False, 'propose: one sentence (1-300 chars) explaining why the anchors support the candidate; required.')`
- summary: append `' propose requires a warrant: one sentence explaining why the anchors support the candidate.'`
- returns: add `warrant` to the version shape and `PROPOSAL_INVALID` to the refusal list.

`opencode/mockup/public_dto.py` — `_HELP` text only (no new record yet):

- `PROPOSAL_INVALID` strict/lite: mention `text`, `anchors` and `warrant`.
- `PROPOSAL_CONFLICT` strict/lite: "different anchors **or warrant**".
- `REVIEW_STALE` strict/lite: "text, anchors **or warrant**".

### 1.6 GREEN — mirror the tree

Copy the changed engine files from `opencode/` to `claude/`:

```powershell
Copy-Item opencode/mockup/distillate.py claude/mockup/distillate.py -Force
Copy-Item opencode/mockup/admission.py claude/mockup/admission.py -Force
Copy-Item opencode/mockup/server.py claude/mockup/server.py -Force
Copy-Item opencode/mockup/claim_entry.py claude/mockup/claim_entry.py -Force
Copy-Item opencode/mockup/public_dto.py claude/mockup/public_dto.py -Force
```

Verify:

```powershell
foreach ($f in 'distillate.py','admission.py','server.py','claim_entry.py','public_dto.py') {
  $a = (Get-FileHash "opencode/mockup/$f" -Algorithm SHA256).Hash
  $b = (Get-FileHash "claude/mockup/$f" -Algorithm SHA256).Hash
  "$f $($a -eq $b)"
}
```

### 1.7 GREEN — run the checks

```powershell
& $py -B tests/check_distillate_pipeline.py
& $py -B tests/check_distillate_audit.py
& $py -B tests/check_statement_capture.py
```

All three must PASS in both trees. Task 1 does not add any `audit` call, so
this commit is green without the next task.

Commit:

```
feat: require a warrant on propose and show it per version
```

---

## Task 2 — Review binding and read-only audit

### 2.1 RED — `tests/check_distillate_audit.py`

Add after the existing review cases:

```python
# 8. the review binds the warrant digest
cap = distillate.capture(svc, 'Мы фиксируем правило привязки warrant.', 's7')
if cap.get('status') != 'STATEMENT_RECORDED':
    bad('capture warrant binding: %r' % cap)
sid7 = cap['source_id']
W1 = 'Якорь называет правило привязки, поэтому кандидат сохраняет решение.'
W2 = 'Другой якорь описывает то же правило, но обоснование сформулировано иначе.'
r = svc.distillate('propose', source=sid7,
                   text='Мы фиксируем правило привязки warrant.',
                   anchors=[['правило привязки warrant']], warrant=W1)
if r.get('status') != 'PROPOSED':
    bad('propose warrant binding: %r' % r)
vid7 = r['versions'][-1]['claim_id']
v = svc.distillate('validate', source=sid7)
if v.get('status') != 'VALIDATED':
    bad('validate warrant binding: %r' % v)
review = v.get('review') or {}
if review.get('warrant_digest') != distillate.digest(W1):
    bad('the review must store the warrant digest: %r' % review)
# editing the warrant after validate makes the review stale
svc.annotate(vid7, 'property', name='distillate_warrant',
             value=json.dumps({'v': 1, 'text': W2, 'digest': distillate.digest(W2)},
                              ensure_ascii=False, sort_keys=True),
             reason='gold corpus stale warrant')
stale = svc.distillate('accept', source=sid7)
if stale.get('status') != 'REVIEW_STALE':
    bad('a changed warrant must make accept REVIEW_STALE: %r' % stale)
shown = svc.distillate('show', source=sid7)
if shown['versions'][-1]['state'] != 'proposed':
    bad('a changed warrant must degrade the state to proposed: %r' % shown['versions'][-1])
```

Add a legacy-review unit assertion. Use a fresh source whose current version
is the extractive v1 (no warrant property), because `sid7` now carries W2 and
a legacy review without `warrant_digest` would correctly fail:

```python
# 9. a 0.2.4 review without warrant_digest still passes when the version has no warrant
legacy_cap = distillate.capture(svc, 'Мы фиксируем legacy проверку.', 's8')
if legacy_cap.get('status') != 'STATEMENT_RECORDED':
    bad('capture legacy review: %r' % legacy_cap)
with svc.store.read() as c:
    source_row, root_id = distillate._resolve_target(c, legacy_cap['source_id'], None)
    source_text = bytes(source_row['raw']).decode('utf8', 'replace')
    versions = distillate._versions(c, root_id)
    current = versions[-1]
    props = distillate._properties(c, current['claim_id'])
    spans = props.get('basis_spans')
    legacy = {'verdict': 'pass', 'candidate_digest': current['raw_sha256'],
              'source_digest': distillate.raw_hash(source_text.encode('utf8')),
              'anchors_digest': distillate._anchors_digest(spans)}
    if not distillate._review_pass(current, legacy, spans, source_text, props):
        bad('a legacy review must pass when the version has no warrant')
```

Add audit assertions after the archived-source block:

```python
# 10. audit is read-only and reports a clean v1
before_claims, before_events = count_rows('claims'), count_rows('events')
clean = distillate.capture(svc, 'Мы фиксируем чистый слой. Мы проверяем результат.', 's9')
if clean.get('status') != 'STATEMENT_RECORDED':
    bad('capture clean audit: %r' % clean)
a = svc.distillate('audit', source=clean['source_id'])
if a.get('status') != 'AUDITED' or a.get('health') != 'OK':
    bad('audit of a clean v1: %r' % a)
codes = {f['code'] for f in a.get('findings') or []}
if 'EXTRACTED_V1' not in codes or 'ANCHORS' not in codes or 'COMPRESSION' not in codes:
    bad('audit must report the v1/anchor/compression findings: %r' % codes)
if count_rows('claims') != before_claims or count_rows('events') != before_events:
    bad('audit must not write to the ledger')

# 11. audit target resolution
if svc.distillate('audit').get('status') != 'INVALID_FIELD':
    bad('audit without a target must be INVALID_FIELD')
if svc.distillate('audit', source='no-such-id').get('status') != 'STATEMENT_NOT_FOUND':
    bad('audit of an unknown source must be STATEMENT_NOT_FOUND')

# 12. audit on an archived source stays readable, health ATTENTION, writes blocked
a = svc.distillate('audit', source=sid)
if a.get('health') != 'ATTENTION' or 'SUPERSEDED' not in {f['code'] for f in a['findings']}:
    bad('audit of an archived source: %r' % a)
if 'show' not in a['allowed_actions'] or 'propose' not in a['blocked_actions']:
    bad('an archived source must keep show and block propose: %r' % a)

# 13. audit on a disputed source is BLOCKED
cap = distillate.capture(svc, 'Мы фиксируем правило спора.', 's10')
if cap.get('status') != 'STATEMENT_RECORDED':
    bad('capture dispute audit: %r' % cap)
svc.distillate('dispute', source=cap['source_id'], note='gold corpus dispute')
a = svc.distillate('audit', source=cap['source_id'])
if a.get('health') != 'BLOCKED' or 'DISPUTED' not in {f['code'] for f in a['findings']}:
    bad('audit of a disputed source: %r' % a)

# 14. audit detects a corrupted basis_spans candidate digest; the review is stale
cap = distillate.capture(svc, 'Мы фиксируем слой проверки.', 's11')
if cap.get('status') != 'STATEMENT_RECORDED':
    bad('capture anchors integrity: %r' % cap)
sid11 = cap['source_id']
r = svc.distillate('propose', source=sid11, text='Мы фиксируем слой.',
                   anchors=[['Мы фиксируем слой проверки.']],
                   warrant='Якорь называет слой проверки, поэтому сжатие сохраняет решение.')
if r.get('status') != 'PROPOSED':
    bad('propose anchors integrity: %r' % r)
v = svc.distillate('validate', source=sid11)
if v.get('status') != 'VALIDATED':
    bad('validate anchors integrity: %r' % v)
vid11 = r['versions'][-1]['claim_id']
with svc.store.read() as c:
    spans = distillate._properties(c, vid11)['basis_spans']
spans['candidate_digest'] = '0' * 64
svc.annotate(vid11, 'property', name='basis_spans',
             value=json.dumps(spans, ensure_ascii=False, sort_keys=True),
             reason='gold corpus corrupted candidate digest')
a = svc.distillate('audit', source=sid11)
codes = {f['code'] for f in a['findings']}
if a.get('health') != 'BLOCKED' or 'CANDIDATE_DIGEST_MISMATCH' not in codes:
    bad('audit must detect a corrupted candidate digest: %r' % a)
if 'REVIEW_STALE' not in codes or 'accept' not in a['blocked_actions']:
    bad('a corrupted candidate digest must make the review stale: %r' % a)
```

The scenario needs `count_rows`; add `sqlite3` to its import line (it is not
currently imported in `check_distillate_audit.py`):

```python
import ast, json, os, sqlite3, sys
```

and define:

```python
def count_rows(table):
    db = sqlite3.connect(os.path.join(project, '.dom-memory', 'main', 'dom.sqlite3'))
    try:
        return db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
    finally:
        db.close()
```

### 2.1b RED — `tests/check_statement_capture.py` audit wiring

Add after the existing `show` checks (this is the service+projection path, not
the stdio path; the real stdio probe is Task 3):

```python
r9a = call_tool(tree, project, env, action='audit', source=source_id)
if r9a.returncode != 0 or not r9a.stdout.strip():
    print('FAIL[%s]: audit crashed: rc=%s err=%r' % (tree, r9a.returncode, r9a.stderr[-400:]))
    return False
audited = json.loads(r9a.stdout)
if audited.get('status') != 'AUDITED' or audited.get('health') != 'OK':
    print('FAIL[%s]: audit must answer AUDITED/OK: %r' % (tree, audited))
    return False
```

### 2.2 GREEN — review binding

In `opencode/mockup/distillate.py`:

```python
def _review_pass(version, review, spans, source_text, props=None):
    if not isinstance(review, dict) or review.get('verdict') != 'pass':
        return False
    if review.get('candidate_digest') != version['raw_sha256']:
        return False
    if review.get('source_digest') != raw_hash(source_text.encode('utf8')):
        return False
    if not isinstance(spans, dict) or spans.get('candidate_digest') != version['raw_sha256']:
        return False
    if review.get('anchors_digest') != _anchors_digest(spans):
        return False
    present, _text, wdigest, ok = _warrant_value(props or {})
    if present:
        if not ok or review.get('warrant_digest') != wdigest:
            return False
    elif review.get('warrant_digest') is not None:
        return False
    return True
```

The `spans.get('candidate_digest')` check is new: a spans record that
describes another text can no longer back a passing review. It makes
`CANDIDATE_DIGEST_MISMATCH` in the audit agree with `accept`.

Update `_state` — a stale review must not report `validated`; compute
`passed` once and use it for both `accepted` and `validated`:

```python
    passed = _review_pass(version, review, spans, source_text, props)
    if passed and _accept_matches(version, review, props.get('distillate_accept')):
        return 'accepted'
    if isinstance(review, dict) and review.get('verdict') == 'pass' and passed:
        return 'validated'
```

Without the second `passed` condition, a changed warrant would leave the
state `validated` (the verdict is still `pass`) and the spec's "show reports
proposed" would be false.

Update `_accept`:

```python
        if not _review_pass(current, review, props.get('basis_spans'), source_text, props):
            raise Denied('REVIEW_STALE',
                         hint='The review no longer matches the text, anchors or warrant; run validate again.')
```

Update `_validate`:

```python
        present, _wtext, wdigest, wok = _warrant_value(props)
        if present and not wok:
            raise Denied('PROPOSAL_INVALID', field='warrant',
                         hint='The stored warrant is corrupt (its digest does not match its text); '
                              're-propose the same text and anchors with a valid warrant.')
        warrant_digest = wdigest if present else None
        ...
        if isinstance(existing, dict) and existing.get('validator') == VALIDATOR \
                and existing.get('candidate_digest') == candidate_digest \
                and existing.get('anchors_digest') == anchors_digest \
                and existing.get('source_digest') == source_digest \
                and existing.get('warrant_digest') == warrant_digest:
            return _finish(svc, source_row['id'], 'ALREADY_RECORDED', 'validate')
        review = {'v': 1, 'validator': VALIDATOR, 'at': ...,
                  'source_id': ..., 'source_digest': source_digest,
                  'candidate_digest': candidate_digest, 'anchors_digest': anchors_digest,
                  'warrant_digest': warrant_digest,
                  'checks': ..., 'failed': ..., 'detail': ...,
                  'verdict': ...}
```

### 2.3 GREEN — audit action

Add `'audit'` to `DISTILLATE_ACTIONS`:

```python
DISTILLATE_ACTIONS = ('show', 'propose', 'validate', 'accept', 'withdraw', 'dispute', 'resolve', 'audit')
WRITE_ACTIONS = ('propose', 'validate', 'accept', 'withdraw', 'dispute', 'resolve')
```

Add the helpers near `_record`:

```python
def _finding(code, severity, message, field=None, hint=None):
    out = {'code': code, 'severity': severity, 'message': message}
    if field is not None:
        out['field'] = field
    if hint is not None:
        out['hint'] = hint
    return out


def _audit_actions(source_archived, source_disputed, current_disputed, loop,
                   current_origin, current_state, review_ok, version_count):
    allowed, blocked = ['show', 'audit'], []

    def allow(action, condition):
        (allowed if condition else blocked).append(action)

    allow('propose', not source_archived and not loop and not source_disputed)
    allow('validate', not source_archived and not loop and not source_disputed
          and not current_disputed and current_origin == 'agent'
          and current_state in ('proposed', 'validated'))
    allow('accept', not source_archived and not loop and not source_disputed
          and not current_disputed and current_state != 'withdrawn' and review_ok)
    allow('withdraw', not source_archived and version_count > 1)
    allow('dispute', True)
    allow('resolve', True)
    return allowed, blocked
```

Add `_audit_next(out, findings)` with the priority list from the spec §4.6.
Use the existing `NextStep` shape `{'tool', 'why', 'arguments'}`.

Add `_audit`:

```python
def _audit(svc, source=None, distillate=None):
    from .claim_entry import _lite_only
    Denied = _denied()
    _lite_only(svc)
    svc.scope()
    svc.ready()
    if source is None and distillate is None:
        raise Denied('INVALID_FIELD', field='source',
                     hint="'audit' needs 'source' (the statement quote) or 'distillate' (any version id).")
    with svc.store.read() as c:
        source_row, root_id = _resolve_target(c, source, distillate)
        source_text = bytes(source_row['raw']).decode('utf8', 'replace')
        try:
            source_payload = json.loads(source_row['payload'])
        except (ValueError, TypeError):
            source_payload = {}
        source_meta = source_payload.get('metadata') or {}
        source_archived = source_row['id'] in _explicit_archived(c)
        source_conflicts = _open_conflicts(c, source_row['id'])
        versions = _versions(c, root_id)
        states = [_state(c, v, k == 1, source_text, source_archived)
                  for k, v in enumerate(versions, 1)]
        current = versions[-1]
        current_state = states[-1]
        props = _properties(c, current['claim_id'])
        review = props.get('distillate_review')
        spans = props.get('basis_spans')
        current_conflicts = _open_conflicts(c, current['claim_id'])
        fails = _fail_count(c, root_id)
        effective = _effective(c, source_row['id'], versions, states)
        warrant = _warrant_public(props)
        findings = []
        # fixed order: source, dispute, loop, warrant, anchors, review,
        # lifecycle, no-effective, info
        ...
        health = ('BLOCKED' if any(f['severity'] == 'blocking' for f in findings)
                  else 'ATTENTION' if any(f['severity'] == 'warning' for f in findings)
                  else 'OK')
        review_ok = (isinstance(review, dict) and review.get('verdict') == 'pass'
                     and _review_pass(current, review, spans, source_text, props))
        allowed, blocked = _audit_actions(
            source_archived, bool(source_conflicts), bool(current_conflicts), fails >= 3,
            _origin_of(props), current_state, review_ok, len(versions))
        out = _record('audit', 'AUDITED', source_id=source_row['id'],
                      source_state=('superseded' if source_archived else
                                    'disputed' if source_conflicts else 'active'),
                      distillate_id=current['claim_id'], logical_claim_id=root_id,
                      effective=effective,
                      versions=[_public_version(c, v, states[k - 1])
                                for k, v in enumerate(versions, 1)],
                      open_conflicts=source_conflicts,
                      failed=list(review.get('failed') or []) if isinstance(review, dict) else [],
                      detail=review.get('detail') or {} if isinstance(review, dict) else {},
                      review=review if isinstance(review, dict) else None)
        out.update(warrant=warrant, metrics={...}, findings=findings,
                   health=health, allowed_actions=allowed, blocked_actions=blocked)
        out['next_steps'] = _audit_next(out, findings)
        return out
```

Finding emission rules, in this exact order:

1. `SOURCE_DIGEST_MISMATCH` blocking if
   `source_meta.get('source_snapshot_digest') != raw_hash(source_text.encode('utf8'))`.
2. `SUPERSEDED` warning if `source_archived`.
3. `DISPUTED` blocking if `source_conflicts` or `current_conflicts`; one finding,
   `field='source'` when the source has the conflict, else `'distillate'`.
4. `DISTILLATE_LOOP` blocking if `fails >= 3`.
5. `WARRANT_MISSING` warning if `_origin_of(props) == 'agent'` and no
   `distillate_warrant` property.
6. `WARRANT_DIGEST_MISMATCH` blocking if the property is present and
   `_warrant_value(props)[3]` is false.
7. `WARRANT_TOO_LONG` warning if present and valid and `len(text) > WARRANT_MAX`.
8. `WARRANT_EQUALS_TEXT` warning if present and valid and
   `_same_text(text) == _same_text(current['text'])`.
9. `ANCHORS_MISSING` blocking if `not isinstance(spans, dict)`.
10. If `spans` is a dict:
    - `ANCHOR_GROUP_MISMATCH` blocking if the number of stored groups differs
      from `len(_candidate_sentences(current['text']))`;
    - `ANCHOR_OFFSET_MISMATCH` blocking if any stored anchor fails
      `0 <= start < end <= len(source_text)` and `source_text[start:end] == quote`;
    - `CANDIDATE_DIGEST_MISMATCH` blocking if
      `spans.get('candidate_digest') != current['raw_sha256']`;
    - `ANCHORS` info with `'%d anchors in %d groups for %d sentences'`.
11. `COMPRESSION` info with
    `'candidate %d chars vs source %d chars (%.2f)'` and the ratio
    `len(current['text']) / len(source_text)` (0.0 if the source is empty).
12. Review:
    - no review and current origin `agent` -> `NOT_VALIDATED` warning;
    - review verdict `fail` -> `REVIEW_FAILED` warning; if `'V4_GROUNDING' in
      review.get('failed', [])`, also `GROUNDING_LOW` warning with the V4
      detail in the message;
    - review verdict `pass` and not `_review_pass` -> `REVIEW_STALE` warning.
13. `WITHDRAWN` warning if `'distillate_withdraw' in props`.
14. `NO_EFFECTIVE` blocking if `effective is None and not source_archived and
    not source_conflicts`.
15. `EXTRACTED_V1` info if `effective is not None and effective.get('origin') == 'extract'`.

Metrics:

```python
sentences = _candidate_sentences(current['text'])
groups = spans.get('sentences') if isinstance(spans, dict) else []
groups = groups if isinstance(groups, list) else []
metrics = {
    'versions': len(versions),
    'sentences': len(sentences),
    'anchor_groups': len(groups),
    'anchors': sum(len(g.get('anchors') or []) for g in groups if isinstance(g, dict)),
    'source_chars': len(source_text),
    'candidate_chars': len(current['text']),
    'compression_ratio': round(len(current['text']) / len(source_text), 3) if source_text else 0.0,
    'failed_reviews': fails,
    'open_conflicts': len(source_conflicts) + len(current_conflicts),
}
```

Update the dispatcher:

```python
    if action == 'audit':
        return _audit(svc, source, distillate)
```

### 2.4 GREEN — DTO and docs

`opencode/mockup/public_dto.py`:

```python
        'Finding': {
            'code': 'str', 'severity': 'str', 'message': 'str',
            'field': ('opt', 'str'), 'hint': ('opt', 'str'),
        },
```

Add to `DistillateState` (all optional so `show`/`propose` stay valid):

```python
            'warrant': ('opt', ('opaque',)),
            'metrics': ('opt', ('opaque',)),
            'findings': ('opt', ('list', 'Finding')),
            'health': ('opt', 'str'),
            'allowed_actions': ('opt', ('list', 'str')),
            'blocked_actions': ('opt', ('list', 'str')),
```

Add `'AUDITED'` to the `dom_distillate` status tuple in `TOOL_RESPONSES`.

`opencode/mockup/claim_entry.py`: update the `action` description to include
`audit`, and append to the summary/returns that audit is read-only and returns
`warrant, metrics, findings, health, allowed_actions, blocked_actions`.

### 2.5 Mirror and run

Copy the changed files to `claude/` again (see 1.6), verify hashes, then:

```powershell
& $py -B tests/check_distillate_pipeline.py
& $py -B tests/check_distillate_audit.py
& $py -B tests/check_statement_capture.py
```

All must PASS in both trees.

Commit:

```
feat: bind the warrant to the review and add a read-only audit
```

---

## Task 3 — Gold corpus and stdio probe

### 3.1 Create `tests/fixtures/semantic_audit/corpus.jsonl`

One JSON object per line. The fields are:

```json
{
  "id": "ru-clean-v1",
  "lang": "ru",
  "statement": "...",
  "steps": [],
  "expect": {
    "source_state": "active",
    "health": "OK",
    "effective_origin": "extract",
    "findings": ["ANCHORS", "COMPRESSION", "EXTRACTED_V1"],
    "warrant_present": false,
    "allowed_actions": ["show", "audit", "propose", "dispute", "resolve"],
    "blocked_actions": ["validate", "accept", "withdraw"],
    "failed_reviews": 0
  }
}
```

Step actions:

- `propose`: `text`, `anchors`, `warrant`, optional `expect_status`,
  `expect_field`.
- `validate`, `accept` (`by`), `dispute` (`note`), `resolve` (`note`):
  optional `expect_status`.
- `archive`: no fields; archives the source.
- `legacy_propose`: `text`, `anchors`; creates an agent version without a
  warrant, exactly like a 0.2.4 proposal.
- `annotate_warrant`: `text`; overwrites the current version's
  `distillate_warrant` property with a valid digest.
- `annotate_warrant_bad_digest`: `text`; writes the text with a deliberately
  wrong digest, simulating an edit outside the tool.
- `tamper_source_digest`: rewrites the source payload's
  `metadata.source_snapshot_digest` to `'0' * 64` after dropping and recreating
  the `immutable_claims_UPDATE` trigger. This is the source-integrity drill;
  the source raw text is unchanged.

The 18 cases:

| # | id | statement / setup | steps | expected health | expected findings | effective | warrant | allowed / blocked |
|---|---|---|---|---|---|---|---|---|
| 1 | `ru-clean-v1` | RU source A | none | OK | ANCHORS, COMPRESSION, EXTRACTED_V1 | extract | false | show,audit,propose,dispute,resolve / validate,accept,withdraw |
| 2 | `en-clean-v1` | EN source A | none | OK | ANCHORS, COMPRESSION, EXTRACTED_V1 | extract | false | same as 1 |
| 3 | `ru-agent-accepted` | RU source A | propose, validate, accept | OK | ANCHORS, COMPRESSION | agent | true | show,audit,propose,accept,withdraw,dispute,resolve / validate |
| 4 | `ru-proposal-refusals` | RU source A | propose with missing/empty/301/equal warrant, each `PROPOSAL_INVALID`/`warrant`; propose with the missing quote `SPAN_NOT_FOUND`/`anchors`; propose with the ambiguous quote `["Мы"]` `SPAN_AMBIGUOUS`/`anchors` | OK | ANCHORS, COMPRESSION, EXTRACTED_V1 | extract | false | same as 1 |
| 5 | `ru-source-digest-mismatch` | RU source A | tamper_source_digest | BLOCKED | ANCHORS, COMPRESSION, EXTRACTED_V1, SOURCE_DIGEST_MISMATCH | extract | false | same as 1 |
| 6 | `ru-v4-low-coverage` | RU source B | propose V4 candidate, validate `REVIEW_FAILED` | ATTENTION | ANCHORS, COMPRESSION, EXTRACTED_V1, GROUNDING_LOW, REVIEW_FAILED | extract | true | show,audit,propose,withdraw,dispute,resolve / validate,accept |
| 7 | `ru-v5-dropped-negation` | RU negation source | propose, validate `REVIEW_FAILED` | ATTENTION | ANCHORS, COMPRESSION, EXTRACTED_V1, REVIEW_FAILED | extract | true | same as 6 |
| 8 | `ru-v5-number-mismatch` | RU number source | propose, validate `REVIEW_FAILED` | ATTENTION | ANCHORS, COMPRESSION, EXTRACTED_V1, REVIEW_FAILED | extract | true | same as 6 |
| 9 | `ru-v6-too-long` | RU short source | propose repeated candidate, validate `REVIEW_FAILED` | ATTENTION | ANCHORS, COMPRESSION, EXTRACTED_V1, REVIEW_FAILED | extract | true | same as 6 |
| 10 | `ru-disputed` | RU source A | propose, validate, accept, dispute source | BLOCKED | ANCHORS, COMPRESSION, DISPUTED | null | true | show,audit,withdraw,dispute,resolve / propose,validate,accept |
| 11 | `ru-archived` | RU source A | propose, validate, accept, archive source | ATTENTION | ANCHORS, COMPRESSION, SUPERSEDED | null | true | show,audit,dispute,resolve / propose,validate,accept,withdraw |
| 12 | `ru-loop` | RU number source | three propose+validate pairs with numbers 11, 12, 13, each `REVIEW_FAILED` | BLOCKED | ANCHORS, COMPRESSION, DISTILLATE_LOOP, EXTRACTED_V1, REVIEW_FAILED | extract | true | show,audit,withdraw,dispute,resolve / propose,validate,accept |
| 13 | `ru-stale-review` | RU source A | propose, validate, annotate_warrant W2 | ATTENTION | ANCHORS, COMPRESSION, EXTRACTED_V1, REVIEW_STALE | extract | true | show,audit,propose,validate,withdraw,dispute,resolve / accept |
| 14 | `en-legacy-missing-warrant` | EN source A | legacy_propose, validate, accept | ATTENTION | ANCHORS, COMPRESSION, WARRANT_MISSING | agent | false | show,audit,propose,accept,withdraw,dispute,resolve / validate |
| 15 | `ru-warrant-too-long-audit` | RU source A | propose, annotate_warrant 301+ chars | ATTENTION | ANCHORS, COMPRESSION, EXTRACTED_V1, NOT_VALIDATED, WARRANT_TOO_LONG | extract | true | show,audit,propose,validate,withdraw,dispute,resolve / accept |
| 16 | `ru-warrant-digest-mismatch` | RU source A | propose W1, annotate_warrant_bad_digest W1 | BLOCKED | ANCHORS, COMPRESSION, EXTRACTED_V1, NOT_VALIDATED, WARRANT_DIGEST_MISMATCH | extract | true | show,audit,propose,validate,withdraw,dispute,resolve / accept |
| 17 | `ru-withdrawn` | RU source A | propose, validate, accept, withdraw | ATTENTION | ANCHORS, COMPRESSION, EXTRACTED_V1, WITHDRAWN | extract | true | show,audit,propose,withdraw,dispute,resolve / validate,accept |
| 18 | `ru-legacy-repair` | RU source A | legacy_propose, validate, accept, propose same text/anchors with W1 `ALREADY_RECORDED`, validate, accept | OK | ANCHORS, COMPRESSION | agent | true | show,audit,propose,accept,withdraw,dispute,resolve / validate |

Texts:

- **RU source A:** `"Мы фиксируем детерминированный слой. Мы делаем ставку на проверяемость результата."`
  - `COMPRESSED = "Мы фиксируем детерминированный слой и делаем ставку на проверяемость результата."`
  - `ANCHORS = [["Мы фиксируем детерминированный слой.", "Мы делаем ставку на проверяемость результата."]]`
  - `W1 = "Якоря называют детерминированный слой и проверяемость результата, поэтому сжатие сохраняет оба решения."`
  - `W2 = "Те же якоря поддерживают то же решение, но обоснование сформулировано иначе."`
- **EN source A:** `"We decided to keep the baseline deterministic. The baseline stays reproducible."`
  - `COMPRESSED_EN = "The baseline stays deterministic and reproducible."`
  - `ANCHORS_EN = [["We decided to keep the baseline deterministic.", "The baseline stays reproducible."]]`
  - `W_EN = "The two baseline sentences state determinism and reproducibility, which the compression preserves."`
- **RU source B (V4):** `"Мы фиксируем детерминированный слой памяти проекта. Мы делаем ставку на проверяемость результата."`
  - candidate `"Мы фиксируем квантовый распределенный хранилищный слой."`
  - anchors `[["Мы фиксируем детерминированный слой памяти проекта."]]`
- **RU negation source:** `"Мы не фиксируем случайные данные."`
  - candidate `"Мы фиксируем случайные данные."`
  - anchors `[["не фиксируем случайные данные."]]`
- **RU number source:** `"Мы фиксируем 10 итераций проверки."`
  - candidate `"Мы фиксируем 12 итераций проверки."`
  - anchors `[["Мы фиксируем 10 итераций проверки."]]`
- **RU short source (V6):** `"Мы фиксируем слой."`
  - candidate `"Мы фиксируем слой, мы фиксируем слой."`
  - anchors `[["Мы фиксируем слой."]]`
- **RU loop:** source `"Мы фиксируем 10 итераций проверки."`; candidates `"Мы фиксируем 11 итераций проверки."`, `"Мы фиксируем 12 итераций проверки."`, `"Мы фиксируем 13 итераций проверки."`; whole-sentence anchors.
- **301+ char warrant:** `"Потому что " + "якорь поддерживает кандидата, " * 12` (the runner computes it; the fixture can store the literal or a `repeat` field — keep the literal for determinism).

If a gate outcome differs when the runner first executes a case, adjust only
the candidate/anchor text so the intended gate is the first failure; do not
change the expected audit codes to match a different failure.

### 3.2 Create `tests/check_semantic_audit.py`

Structure:

```python
"""Gold corpus for the 0.2.5 semantic bridge.

Each JSONL case is a declarative scenario: capture one statement, run the
listed actions, then audit the chain and compare exact expectations.  The
runner executes every case against both host trees and prints recall/precision
as a report; it fails on any exact case mismatch, not on a threshold.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PY = sys.executable
REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / 'tests' / 'fixtures' / 'semantic_audit' / 'corpus.jsonl'

SCENARIO = r'''
import json, os, sqlite3, sys
sys.path.insert(0, sys.argv[1])
project, case = sys.argv[2], json.loads(sys.argv[3])
os.environ['OPENCODE_PROJECT_DIR'] = project
os.chdir(project)
from mockup.paths import plugin_directory
from mockup.admission import Service
from mockup import claim_entry as ce, distillate, public_dto
from mockup.dom_contract import digest, raw_hash


def bad(message):
    print(json.dumps({'case': case['id'], 'error': message}, ensure_ascii=False))
    raise SystemExit(0)


def counts():
    db = sqlite3.connect(os.path.join(project, '.dom-memory', 'main', 'dom.sqlite3'))
    try:
        return (db.execute('SELECT COUNT(*) FROM claims').fetchone()[0],
                db.execute('SELECT COUNT(*) FROM events').fetchone()[0])
    finally:
        db.close()


def legacy_propose(sid, text, anchors):
    with svc.store.read() as c:
        source_row, root_id = distillate._resolve_target(c, sid, None)
        source_text = bytes(source_row['raw']).decode('utf8', 'replace')
        current = distillate._versions(c, root_id)[-1]
        groups = distillate.resolve_anchors(source_text, anchors)
    spans = {'v': 1, 'origin': 'agent',
             'candidate_digest': raw_hash(text.encode('utf8')),
             'sentences': groups}
    updated = ce.update(svc, current['claim_id'], text, 'legacy proposal',
                        idempotency_key='legacy:%s:%s' % (sid, spans['candidate_digest']))
    new_id = updated.get('new_claim_id')
    if not new_id:
        bad('legacy_propose: %r' % updated)
    if not distillate._write_property(svc, new_id, 'basis_spans',
                                      json.dumps(spans, ensure_ascii=False, sort_keys=True),
                                      'legacy anchors'):
        bad('legacy_propose: anchors were not stored')
    return new_id


svc = Service(plugin_directory(), profile='lite', role='owner')
svc.start(request='Gold corpus: semantic bridge audit.')
cap = distillate.capture(svc, case['statement'], 'gold')
if cap.get('status') != 'STATEMENT_RECORDED':
    bad('capture: %r' % cap)
sid = cap['source_id']
for step in case.get('steps', []):
    action = step['action']
    if action == 'legacy_propose':
        legacy_propose(sid, step['text'], step['anchors'])
        continue
    if action == 'annotate_warrant':
        current = svc.distillate('show', source=sid)['versions'][-1]['claim_id']
        svc.annotate(current, 'property', name='distillate_warrant',
                     value=json.dumps({'v': 1, 'text': step['text'],
                                       'digest': digest(step['text'])},
                                      ensure_ascii=False, sort_keys=True),
                     reason='gold corpus warrant')
        continue
    if action == 'annotate_warrant_bad_digest':
        current = svc.distillate('show', source=sid)['versions'][-1]['claim_id']
        svc.annotate(current, 'property', name='distillate_warrant',
                     value=json.dumps({'v': 1, 'text': step['text'],
                                       'digest': '0' * 64},
                                      ensure_ascii=False, sort_keys=True),
                     reason='gold corpus corrupt warrant')
        continue
    if action == 'tamper_source_digest':
        db = sqlite3.connect(os.path.join(project, '.dom-memory', 'main', 'dom.sqlite3'))
        try:
            db.execute('DROP TRIGGER IF EXISTS immutable_claims_UPDATE')
            row = db.execute('SELECT payload FROM claims WHERE id=?', (sid,)).fetchone()
            payload = json.loads(row[0])
            payload.setdefault('metadata', {})['source_snapshot_digest'] = '0' * 64
            db.execute('UPDATE claims SET payload=? WHERE id=?',
                       (json.dumps(payload, ensure_ascii=False, sort_keys=True), sid))
            db.execute("CREATE TRIGGER IF NOT EXISTS immutable_claims_UPDATE "
                       "BEFORE UPDATE ON claims BEGIN SELECT RAISE(ABORT,'IMMUTABLE'); END")
            db.commit()
        finally:
            db.close()
        continue
    if action == 'archive':
        svc.annotate(sid, 'archive', reason='gold corpus archive')
        continue
    kwargs = {k: v for k, v in step.items()
              if k not in ('action', 'expect_status', 'expect_field')}
    before = counts()
    result = svc.distillate(action, source=sid, **kwargs)
    expected = step.get('expect_status')
    if expected and result.get('status') != expected:
        bad('step %s: expected %s, got %r' % (action, expected, result))
    if step.get('expect_field') and result.get('field') != step['expect_field']:
        bad('step %s: expected field %s, got %r' % (action, step['expect_field'], result))
    if expected in ('PROPOSAL_INVALID', 'SPAN_NOT_FOUND', 'SPAN_AMBIGUOUS',
                    'NO_IMPROVEMENT', 'PROPOSAL_CONFLICT') and counts() != before:
        bad('a refused %s changed the ledger' % action)

audit = svc.distillate('audit', source=sid)
projected = public_dto.project_tool('dom_distillate', audit,
                                    scope=svc.context.branches, profile='lite')
print(json.dumps(projected, ensure_ascii=False, sort_keys=True))
'''
```

The outer runner:

```python
def run_case(tree, project, case):
    result = subprocess.run(
        [PY, '-B', '-c', SCENARIO, str(REPO / tree), str(project),
         json.dumps(case, ensure_ascii=False)],
        capture_output=True, text=True, encoding='utf8', errors='replace',
        env=..., cwd=str(project), timeout=180)
    if result.returncode != 0:
        return {'error': (result.stdout + result.stderr)[-700:]}
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        return {'error': 'no output'}
    return json.loads(lines[-1])


def check(tree):
    cases = [json.loads(line) for line in CORPUS.read_text('utf8').splitlines() if line.strip()]
    tp = fp = fn = exact = 0
    for case in cases:
        with tempfile.TemporaryDirectory(prefix='dom-semantic-audit-') as project:
            got = run_case(tree, project, case)
        if 'error' in got:
            print('FAIL[%s/%s]: %s' % (tree, case['id'], got['error']))
            return False
        exp = case['expect']
        problems = []
        if got.get('status') != 'AUDITED': problems.append('status')
        if got.get('source_state') != exp['source_state']: problems.append('source_state')
        if got.get('health') != exp['health']: problems.append('health')
        eff = (got.get('effective') or {}).get('origin')
        if eff != exp['effective_origin']: problems.append('effective')
        if {f['code'] for f in got.get('findings') or []} != set(exp['findings']):
            problems.append('findings')
        if bool(got.get('warrant')) != exp['warrant_present']: problems.append('warrant')
        if got.get('allowed_actions') != exp['allowed_actions']: problems.append('allowed')
        if got.get('blocked_actions') != exp['blocked_actions']: problems.append('blocked')
        if (got.get('metrics') or {}).get('failed_reviews') != exp['failed_reviews']:
            problems.append('failed_reviews')
        if problems:
            print('FAIL[%s/%s]: %s\nexpected: %r\ngot: %r'
                  % (tree, case['id'], ','.join(problems), exp, got))
            return False
        exact += 1
        expected = set(exp['findings'])
        actual = {f['code'] for f in got['findings']}
        tp += len(expected & actual)
        fp += len(actual - expected)
        fn += len(expected - actual)
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    print('  %s/: PASS — %d/%d exact, recall %.3f, precision %.3f'
          % (tree, exact, len(cases), recall, precision))
    return True
```

Add the real stdio probe:

```python
def check_stdio(tree):
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError:
        print('  %s/: stdio SKIP (mcp package missing)' % tree)
        return True
    # create a scratch project, capture a statement with the service,
    # start scripts/dom_server.py with OPENCODE_PROJECT_DIR=project,
    # initialize, list tools, assert dom_distillate is present,
    # call audit -> AUDITED, propose without warrant -> PROPOSAL_INVALID,
    # propose with warrant -> PROPOSED.
```

The probe uses `asyncio.run` and parses `result.content[0].text` as JSON. Use
the same env scrubbing as `check_statement_capture.py`
(`PYTHONIOENCODING=utf-8`, `PYTHONUTF8=1`, remove `DOM_RUNTIME_ROOT`,
`DOM_DIRECTORY`, `DOM_SESSION`).

`main()` runs `check(tree)` and `check_stdio(tree)` for both trees and prints
`PASS: the semantic bridge audit is identical in both trees` on success.

### 3.3 Run

```powershell
& $py -B tests/check_semantic_audit.py
```

Expected: 18/18 exact per tree, recall 1.000, precision 1.000, stdio PASS.
If a V4/V5/V6 case fails, inspect the `failed` list and adjust the candidate
text so the intended gate is the failure; keep the expected audit codes.

Commit:

```
test: gold corpus for the semantic bridge audit
```

---

## Task 4 — Skill v2 and docs

### 4.1 Skill v2

Edit `claude/skills/dom-memory/SKILL.md`, section
`## User statements and their distillates`, then copy the file to
`opencode/skills/dom-memory/SKILL.md`. Keep the files byte-identical.

Replace the current section with:

- A user statement is captured as a source quote + extractive v1. Read it with
  `dom_distillate({"action": "show", ...})`; diagnose it with
  `dom_distillate({"action": "audit", ...})`.
- **Propose only when you can state a warrant.** The warrant is one sentence,
  1-300 characters, explaining why the selected anchors support the candidate.
  It is not a paraphrase and not "the source says so". If you cannot state it,
  ask the user instead of proposing.
- **Anchors:** one inner array per candidate sentence; each quote is verbatim,
  occurs exactly once in the source, and together the quotes cover the
  sentence's claim. Do not anchor a whole paragraph to one sentence, and do not
  use an anchor that only shares a topic.
- **Warrant examples (RU):**
  - good: `"Якоря называют детерминированный слой и проверяемость, поэтому сжатие сохраняет оба решения."`
  - bad: `"Источник это подтверждает."` (no anchors named)
  - bad: repeating the candidate text.
- **Warrant examples (EN):**
  - good: `"The two baseline sentences state determinism and reproducibility, which the compression preserves."`
  - bad: `"The source supports this."`
- **Progressive updates:** one improvement at a time: propose -> validate ->
  accept. Do not chain proposals without accepting; a failed review leaves the
  old version effective, and three failed reviews stop the chain.
- **Do not validate the extractive v1 or a rejected version.** The v1 is not an
  agent proposal (V2 fails); a rejected version needs a new proposal, not
  another validate.
- **Audit:** read `health` (`OK` / `ATTENTION` / `BLOCKED`), `findings`,
  `allowed_actions`, `blocked_actions`, `next_steps`. `audit` is read-only and
  does not judge whether the warrant is true; it checks presence, shape,
  anchors, review binding and lifecycle.
- **Legacy:** an agent version without a warrant is readable and accept-able,
  but `audit` warns `WARRANT_MISSING`. Re-propose the same text and anchors with
  a warrant to repair it; this invalidates the old review, so validate and
  accept again.
- **Anti-patterns:** warrant equal to the candidate; whole-source anchors;
  invented numbers; a summary that drops a negation; accepting without a
  review; using `audit` as a validator.

### 4.2 Spec

Update `docs/claim-brief.md`:

- §12.5 pipeline: `propose(text, anchors, warrant) -> validate -> accept`.
- Add `### 12.15 Warrant (0.2.5)` with the contract, storage, review binding,
  legacy/repair and the "form, not truth" limit.
- Add `### 12.16 Read-only audit (0.2.5)` with the action contract, finding
  table, health roll-up, actions and non-goals.
- §12.13 limits: warrant max 300; audit per-distillate only; no project-wide
  scan; no semantic judge.
- §15 non-goals: no semantic judge, no project-wide audit in 0.2.5.

### 4.3 NOT_DONE and README

`NOT_DONE.md`:

- Replace "The v2 refinement skill is planned, not implemented (П4.7)" with
  "The v2 skill is implemented in 0.2.5; it is an instruction, not a runtime
  gate."
- Add: "Audit is per-distillate only; there is no project-wide health scan
  yet."
- Add: "A warrant is not authenticated or semantically judged; a fluent false
  warrant passes the form check."
- Add: "The gold corpus is 18 hand-written cases; recall/precision are a
  report, not a benchmark."

`README.md`:

- Update the `VERSION` line to 0.2.5.
- Add `python tests/check_semantic_audit.py` to the self-check list.

Commit:

```
docs: skill v2 and the 0.2.5 contract
```

---

## Task 5 — Release 0.2.5

### 5.1 Version bump

Set `0.2.5` in:

- `VERSION`
- `claude/VERSION`
- `opencode/VERSION`
- `claude/.claude-plugin/plugin.json`
- `opencode/package.json`
- `pyproject.toml`
- `README.md` (the `VERSION` line)

Verify:

```powershell
Select-String -Path VERSION,claude/VERSION,opencode/VERSION,pyproject.toml,claude/.claude-plugin/plugin.json,opencode/package.json -Pattern '0\.2\.5'
```

### 5.2 Full check suite

```powershell
$py = 'E:\opencode_harness_portable\.venv\Scripts\python.exe'
& $py -B tests/smoke_cold_start.py
& $py -B tests/check_plan_context.py
& $py -B tests/check_inbox_status.py
& $py -B tests/check_plan_identity.py
& $py -B tests/check_statement_capture.py
& $py -B tests/check_distillate_extract.py
& $py -B tests/check_distillate_pipeline.py
& $py -B tests/check_distillate_audit.py
& $py -B tests/check_semantic_audit.py
```

Every check must PASS. The distillate checks run both trees internally.

### 5.3 Build dist

```powershell
& $py tools/build_zip.py
Remove-Item dist/opencode/opencode-dom-memory-0.2.4.zip -ErrorAction SilentlyContinue
```

Inspect the new archives:

```powershell
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::OpenRead((Resolve-Path 'dist/opencode/opencode-dom-memory-0.2.5.zip'))
$zip.Entries | Where-Object { $_.FullName -match 'VERSION|distillate.py|public_dto.py' } | ForEach-Object { $_.FullName }
$zip.Dispose()
```

The archive must contain `VERSION` = 0.2.5 and the changed modules.

### 5.4 Install target

Target:
`E:\opencode_harness_portable\projects\omh-baseline-dom-mcp\.claude\worktrees\mcp-llm-server-054018\dist\claude\dom-memory`

Copy the `claude/` tree over the target (the target is the unpacked Claude
plugin; do not touch the project database, which lives under the project's
`.dom-memory/`):

```powershell
$target = 'E:\opencode_harness_portable\projects\omh-baseline-dom-mcp\.claude\worktrees\mcp-llm-server-054018\dist\claude\dom-memory'
Copy-Item claude/* $target -Recurse -Force
Copy-Item claude/.claude-plugin $target/.claude-plugin -Recurse -Force
```

The second line is required: `Copy-Item claude/*` does not match the hidden
`.claude-plugin` directory in PowerShell, and the target's plugin manifest
would otherwise stay at 0.2.4.

Verify `VERSION`, the plugin manifest and hashes:

```powershell
Get-Content "$target/VERSION"
Get-Content "$target/.claude-plugin/plugin.json"
foreach ($f in 'mockup/distillate.py','mockup/public_dto.py','mockup/server.py','mockup/claim_entry.py','mockup/admission.py','skills/dom-memory/SKILL.md') {
  $a = (Get-FileHash "claude/$f" -Algorithm SHA256).Hash
  $b = (Get-FileHash "$target/$f" -Algorithm SHA256).Hash
  "$f $($a -eq $b)"
}
```

`VERSION` is `0.2.5`, `plugin.json` has `"version": "0.2.5"`, and every hash
line ends `True`.

### 5.5 Commit, push, probe

```powershell
git add -A
git commit -m "release: 0.2.5 semantic bridge and audit"
git push origin main
```

Run the stdio probe against the install target (adapt
`C:\Temp\opencode\probe_mcp.py`):

1. `initialize` and `tools/list`: `dom_distillate` is present.
2. Capture a statement in a scratch project (or reuse a scratch project with a
   captured source).
3. `dom_distillate(action="audit", source=<sid>)` -> `AUDITED`.
4. `dom_distillate(action="propose", source=<sid>, text=..., anchors=...)`
   without a warrant -> `PROPOSAL_INVALID`, `field="warrant"`.
5. The same proposal with a warrant -> `PROPOSED`.

The live MCP process loads the install target at startup. A full OpenCode
restart is required after the copy; tell the user explicitly. After the
restart, verify the live tool surface once more with
`dom_distillate(action="audit", ...)`.

### 5.6 Final state

```powershell
git status --short
git log --oneline -5
git rev-parse --short HEAD
git rev-parse --short origin/main
```

Expected: clean working tree (except the ignored/untracked `.opencode/` runtime
state, which is not committed), HEAD equals `origin/main`, and the release
commit is on top.

---

## Acceptance checklist

- [ ] `propose` without a warrant -> `PROPOSAL_INVALID(field="warrant")`, no
      claim/event change.
- [ ] A valid warrant is stored as `distillate_warrant`, shown per version, and
      `validate` stores `warrant_digest`.
- [ ] Editing the warrant after `validate` -> `REVIEW_STALE`, `accept` refuses,
      `show` state degrades to `proposed`.
- [ ] A warrant property whose digest does not match its text is refused at
      `validate` (`PROPOSAL_INVALID(field="warrant")`), and audit reports
      `WARRANT_DIGEST_MISMATCH`; a warrant over 300 characters reports
      `WARRANT_TOO_LONG`.
- [ ] A tampered source digest is reported by audit as `SOURCE_DIGEST_MISMATCH`
      and `BLOCKED`.
- [ ] A `basis_spans.candidate_digest` that does not match the version makes
      `_review_pass` false: `show` is not `validated`, `accept` refuses, audit
      reports `CANDIDATE_DIGEST_MISMATCH` + `REVIEW_STALE`.
- [ ] A legacy version without a warrant remains readable, validate-able and
      accept-able; `audit` warns `WARRANT_MISSING`.
- [ ] Re-proposing the same text and anchors with a warrant repairs a legacy
      version; validate and accept again make it effective.
- [ ] `audit` is read-only: claim/event counts unchanged; no review/property
      write; no V1-V8 re-run.
- [ ] `audit` on an archived source: `ATTENTION`, `SUPERSEDED`, write actions
      blocked.
- [ ] `audit` on a disputed source: `BLOCKED`, `DISPUTED`.
- [ ] Gold corpus: 18/18 exact per tree; recall/precision printed.
- [ ] All existing checks plus `check_semantic_audit.py` green in both trees.
- [ ] `VERSION` 0.2.5 in root and both trees; dist rebuilt; install target
      updated including `.claude-plugin/plugin.json`; live MCP exposes `audit`
      and `warrant`.
- [ ] `docs/claim-brief.md`, `NOT_DONE.md`, `README.md`, skill v2 updated.
- [ ] Shared engine/skill files byte-identical in `claude/` and `opencode/`.

## Risks and review focus

- **Warrant false confidence.** The runtime checks form only. Review the skill
  and docs wording: they must say the warrant is not proof and `audit` does not
  judge truth.
- **Breaking change.** `warrant` is required on `propose`. Review every
  `propose` call in tests and docs; a missing warrant in a negative test can
  mask the intended refusal (`SPAN_NOT_FOUND` vs `PROPOSAL_INVALID`). The
  archived-source test is the known trap.
- **Audit becoming a second validator.** Review `_audit` for any `run_checks`,
  `_write_property`, `ce.annotate`, `ce.update` or `svc.capability('submit')`
  call. There must be none.
- **Review binding drift.** `_review_pass` is called by `_state`, `_accept` and
  `_audit`. All three must pass the current `props`; a missed call site makes a
  changed warrant invisible.
- **DTO strictness.** Every audit result is projected through
  `public_dto.project_tool`; a missing `Finding` field or an unknown key fails
  the gold corpus. Keep the new fields optional for `show`/`propose`.
- **Corpus overfitting.** The corpus is behavioural evidence, not a benchmark.
  Do not add statistical thresholds; keep exact per-case assertions.
- **Tree drift.** The engine is duplicated. Copy changed files and verify
  SHA256 before each commit.
