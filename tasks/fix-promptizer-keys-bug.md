# Task: Fix promptizer.py KEYS NameError (BLOCKER)

## Summary
`opencode/mockup/promptizer.py:157` references undefined variable `KEYS`, causing
`project_brief()` to crash with `NameError`. This blocks the entire DOM MEMORY INDEX
injection — the agent sees no plan, no CURRENT line, no CAP.

## File
`opencode/mockup/promptizer.py`, function `resolve()`, **line 157**:
```python
raw = props.get(KEYS[name])   # NameError: name 'KEYS' is not defined
```

`KEYS` is referenced but was never defined in the module scope. `SPECS` (line 16) and
`CLAUSE_MARKERS` (line 61) exist, but `KEYS` does not.

## Symptom
```
NameError: name 'KEYS' is not defined
```
at `promptizer.py:157`, called from `brief.py:226`:
```python
step_meaning = promptizer.resolve(c, 'current_meaning', curr_props, ...)
```

The entire `project_brief()` crashes, so the agent never receives:
- DOM MEMORY INDEX header
- CURRENT task line  
- CAP envelope → no skill queue
- NEXT TASKS
- Risks, context

## Fix

Add a `KEYS` dictionary mapping each promptizer spec name to its
corresponding DOM property key on the header claim:

```python
KEYS = {
    'current_meaning': 'context',
    'why': 'why',
    'now': 'now',
    'vector': 'vector',
    'boundaries': 'boundaries',
    'tools': 'tools',
    'gits': 'gits',
}
```

Insert this **after** `CLAUSE_MARKERS` (currently the last variable before `resolve()`).

The `resolve()` function (lines 153-174) checks in order:
1. `KEYS[name]` property → if present, use it (fast path)
2. `context` string markers → clause match
3. Linked claims → multi-claim synthesis
4. Fallback → empty result

Without `KEYS`, step 1 always crashes, so none of the fallbacks ever run.

## How this was found

Discovered during E2E testing of **П6.1 (Pre-flight Schema Sync Gate)**. The schema_sync_gate
works perfectly (3/3 items migrated, accept→caps mapping verified). But calling `project_brief()`
to verify the chain crashes at this pre-existing bug.

Full test: `tests/check_e2e_schema_sync.py` (23/23 checks pass, 1 pre-existing blocker documented).

## DOM Reference
- Claim: `f008eaae` (IA100, П1.1)
- Keywords: `bug`, `promptizer`, `KEYS`, `blocker`, `brief`, `NameError`

## Priority
**HIGH** — blocks all agent plan perception. Without this fix, the DOM MEMORY INDEX
is invisible and the skill queue is empty.

## Affected files
- `opencode/mockup/promptizer.py` — add KEYS dict
- (optional) verify with `python -B tests/check_e2e_schema_sync.py` — after fix, 
  `project_brief()` should output CURRENT with CAP

## Not affected
- `opencode/scripts/schema_sync_gate.py` — independent, does not import promptizer
- `opencode/hooks/plan_check_hook.py` — calls brief, but fail-open on error
- `opencode/mockup/brief.py` — consumer, not source of the bug