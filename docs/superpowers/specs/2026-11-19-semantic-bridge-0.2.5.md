# 0.2.5 — Semantic bridge + audit

Status: approved design brief, 2026-11-19.
Baseline: 0.2.4 (`f60cd84`), VERSION 0.2.4, all existing checks green.
Scope: one minor release. No new dependencies, no model, no network, no randomness.

## 1. Problem

0.2.4 made capture and the distillate chain deterministic: a captured source is a
verbatim quote, the extractive v1 has resolved anchors, and `propose -> validate
(V1-V8) -> accept` is recomputed from the ledger. The remaining risk is
semantic: an agent can propose a fluent distillate whose anchors exist but whose
warrant — why these anchors support this text — is missing or empty.

The runtime cannot judge semantic truth. It can require the agent to state a
warrant, store it append-only, bind it to the review, and audit the chain
read-only. That is the semantic bridge of 0.2.5.

## 2. Non-goals

- No runtime semantic extraction, NER, LLM, network or randomness.
- No semantic judge in `validate` or `accept`; the runtime checks form and
  grounding, never meaning.
- No project-wide audit; `audit` is per-distillate. A later `dom_health` may
  aggregate.
- No stale/review-after lifecycle, no external extractor interop, no
  auto-accept or auto-repair.
- No new dependencies.

## 3. Warrant contract

### 3.1 Input

`dom_distillate(action="propose", ...)` gains a required `warrant`:

- one sentence, non-empty after `strip()`, at most **300** characters;
- must not equal the candidate text after whitespace/case normalization;
- validated before anchors and before any ledger write;
- missing or invalid -> `PROPOSAL_INVALID(field="warrant")`, no ledger change.

The same `warrant` is required on a same-text repair proposal. It is not used by
`validate`, `accept`, `withdraw`, `dispute`, `resolve` or `audit`.

### 3.2 Storage

Warrant is stored as the append-only property `distillate_warrant` on the
version claim:

```json
{"v": 1, "text": "<the sentence>", "digest": "<sha256(canonical(text))>"}
```

`digest` is the existing `mockup.dom_contract.digest`, not a raw string hash.
The property is written on the new version after `claim_entry.update`; a retry
with the same text, anchors and warrant replays the version without a duplicate.

`show` includes a `warrant` object (or `null`) on every version:

```json
{"v": 1, "text": "...", "digest": "...", "shape_ok": true}
```

The extractive v1 has `warrant: null` by design.

### 3.3 Review binding

`validate` stores `warrant_digest` in the review body:

- the digest of the current version's warrant when it is present and valid;
- `null` for a legacy version with no warrant property.

`_review_pass(version, review, spans, source_text, props)` returns false when:

- `review["candidate_digest"]` does not match the version's `raw_sha256`;
- `review["source_digest"]` does not match the source text;
- `basis_spans` is not a dict, or its `candidate_digest` does not match the
  version's `raw_sha256` (a spans record for another text cannot back a review);
- `review["anchors_digest"]` does not match the stored spans;
- a warrant property is present and its stored digest does not match its text;
- a warrant property is present and `review["warrant_digest"]` differs;
- no warrant property exists and the review carries a non-null
  `warrant_digest`.

A 0.2.4 review without the `warrant_digest` key is treated as `null`: a legacy
version remains validate/accept-able.

`_state` computes `_review_pass` once and requires it for both `accepted` and
`validated`. A review whose verdict is still `pass` but whose binding broke
(the warrant, anchors or candidate digest changed) therefore reports `proposed`,
not `validated`.

`_validate` also refuses when the stored warrant property is present but its
digest does not match its text: `PROPOSAL_INVALID(field="warrant")`, no review
write. Re-proposing the same text and anchors with a valid warrant repairs it.

Changing the warrant after `validate` therefore makes the review stale:
`accept` refuses `REVIEW_STALE`, `show` reports `proposed`, and `audit` reports
`REVIEW_STALE`.

### 3.4 Legacy and repair

- A 0.2.4 version without `distillate_warrant` stays readable, validate-able
  and accept-able.
- `audit` reports `WARRANT_MISSING` as a warning for an agent version without a
  warrant.
- Re-proposing the same text and anchors with a warrant on a legacy current
  version writes the warrant property and returns `ALREADY_RECORDED` with
  `repaired=true`. This invalidates the old review; run `validate` and `accept`
  again.
- Re-proposing the same text and anchors with a different warrant on a version
  that already has one is `PROPOSAL_CONFLICT`.

## 4. Read-only audit

### 4.1 Contract

`dom_distillate(action="audit")` takes exactly one target: `source` or
`distillate`. If both are given they must belong to the same chain; otherwise
`STATEMENT_NOT_FOUND`. If neither is given, `INVALID_FIELD(field="source")`.

The action is lite-only like the rest of `dom_distillate`. It is read-only:

- no review, property, claim or event writes;
- no V1-V8 re-run;
- no accept, withdraw, dispute or resolve;
- no semantic judgement of the warrant.

It returns status `AUDITED` plus the normal chain fields (`source_id`,
`source_state`, `distillate_id`, `logical_claim_id`, `effective`, `versions`,
`open_conflicts`, `failed`, `detail`, `review`, `repaired`, `next_steps`) and
the audit fields below.

### 4.2 Audit fields

```json
{
  "status": "AUDITED",
  "warrant": {"v": 1, "text": "...", "digest": "...", "shape_ok": true},
  "metrics": {
    "versions": 2,
    "sentences": 1,
    "anchor_groups": 1,
    "anchors": 2,
    "source_chars": 84,
    "candidate_chars": 79,
    "compression_ratio": 0.94,
    "failed_reviews": 0,
    "open_conflicts": 0
  },
  "findings": [
    {"code": "ANCHORS", "severity": "info", "message": "2 anchors in 1 group for 1 sentence"},
    {"code": "COMPRESSION", "severity": "info", "message": "candidate 79 chars vs source 84 chars (0.94)"}
  ],
  "health": "OK",
  "allowed_actions": ["show", "audit", "propose", "accept", "withdraw", "dispute", "resolve"],
  "blocked_actions": ["validate"],
  "next_steps": []
}
```

`warrant` is the current version's warrant (or `null`). Per-version warrants are
in `versions`.

### 4.3 Findings

Findings are deterministic and emitted in a fixed order. Severity is one of
`blocking`, `warning`, `info`.

| Code | Severity | Condition |
|---|---|---|
| `SOURCE_DIGEST_MISMATCH` | blocking | source metadata `source_snapshot_digest` != `raw_hash(source_text)` |
| `SUPERSEDED` | warning | the source is explicitly archived |
| `DISPUTED` | blocking | an open conflict on the source or the current version |
| `DISTILLATE_LOOP` | blocking | three or more failed reviews on the logical claim |
| `WARRANT_MISSING` | warning | current version is agent-origin and has no warrant property |
| `WARRANT_DIGEST_MISMATCH` | blocking | warrant property present but its stored digest does not match its text |
| `WARRANT_TOO_LONG` | warning | warrant text longer than 300 characters |
| `WARRANT_EQUALS_TEXT` | warning | warrant normalized equal to the current text |
| `ANCHORS_MISSING` | blocking | current version has no `basis_spans` dict |
| `ANCHOR_GROUP_MISMATCH` | blocking | anchor groups != candidate sentences |
| `ANCHOR_OFFSET_MISMATCH` | blocking | a stored anchor does not resolve to `source[start:end] == quote` |
| `CANDIDATE_DIGEST_MISMATCH` | blocking | `basis_spans.candidate_digest` != current `raw_sha256` |
| `NOT_VALIDATED` | warning | agent version has no review |
| `REVIEW_FAILED` | warning | latest review verdict is `fail` |
| `GROUNDING_LOW` | warning | the failed review names `V4_GROUNDING` |
| `REVIEW_STALE` | warning | review verdict is `pass` but `_review_pass` is false |
| `WITHDRAWN` | warning | current version has `distillate_withdraw` |
| `NO_EFFECTIVE` | blocking | no effective version and the source is neither archived nor disputed |
| `ANCHORS` | info | anchor counts for the current version |
| `COMPRESSION` | info | candidate/source character counts and ratio |
| `EXTRACTED_V1` | info | the effective version is the extractive v1 |

`WARRANT_TOO_LONG` and `WARRANT_EQUALS_TEXT` are normally unreachable through
`propose`; they guard a ledger annotated outside the tool.

### 4.4 Health

`health` is only a severity roll-up:

- `BLOCKED` if any blocking finding;
- `ATTENTION` if any warning and no blocking;
- `OK` otherwise (info only).

No numeric quality score. An archived or superseded source is `ATTENTION`, not
`BLOCKED`: it stays readable, but its write actions are blocked.

### 4.5 Actions

`allowed_actions` is advisory and starts with `show`, `audit`; the six write
actions follow in this fixed order: `propose`, `validate`, `accept`, `withdraw`,
`dispute`, `resolve`. `blocked_actions` is the complement of the write actions.

| Action | Allowed when |
|---|---|
| `propose` | source not archived, no loop, source not disputed |
| `validate` | source not archived, no loop, source/current not disputed, current origin `agent`, current state `proposed` or `validated` |
| `accept` | source not archived, no loop, source/current not disputed, review verdict `pass` and `_review_pass` true |
| `withdraw` | source not archived, more than one version |
| `dispute` | always |
| `resolve` | always |

`blocked_actions` means "do not call now: the tool will refuse or the action
cannot make progress". Validating the extractive v1 or a rejected version is
blocked even though the tool would accept the call and fail the gates.

### 4.6 Next steps

Deterministic, in this priority:

1. `SUPERSEDED` -> `dom_find` for the replacement source.
2. `DISPUTED` -> `dom_distillate(action="resolve", ...)`.
3. `WARRANT_MISSING` on a proposed/rejected current version -> re-propose the
   same text and anchors with a warrant.
4. `REVIEW_STALE` -> `dom_distillate(action="validate", ...)`.
5. current `proposed` -> validate.
6. current `rejected` -> propose.
7. current `validated` -> accept.
8. current `withdrawn` or no effective -> propose.
9. otherwise empty. A loop has no tool next step: the finding hint says to ask
   the user for a new instruction.

## 5. Skill v2

The shared skill (`claude/skills/dom-memory/SKILL.md` and
`opencode/skills/dom-memory/SKILL.md`, byte-identical) gets a rewritten
"User statements and their distillates" section:

- when to propose and when to ask the user instead;
- how to choose anchors: one group per candidate sentence, verbatim, unique,
  covering the claim;
- warrant rules: one sentence, 1-300 characters, why the anchors support the
  candidate, never a paraphrase of the candidate;
- progressive updates: one improvement at a time, validate, accept, then read
  `audit`;
- anti-patterns: warrant equal to the text, whole-source anchors, invented
  numbers, validating the v1 or a rejected version, chaining proposals without
  accepting;
- RU and EN examples;
- how to read `audit` findings, health, allowed/blocked actions.

The skill is an instruction, not a runtime gate. The runtime remains
deterministic.

## 6. Gold corpus

`tests/fixtures/semantic_audit/corpus.jsonl` holds 18 RU/EN scenarios. Each
line is one case:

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

Steps are declarative: `propose`, `validate`, `accept`, `dispute`, `resolve`,
`archive`, `legacy_propose`, `annotate_warrant`,
`annotate_warrant_bad_digest`, `tamper_source_digest`. A step may carry
`expect_status`; a mismatch fails the case.

- `legacy_propose` writes an agent version with anchors but no warrant,
  exactly like a 0.2.4 proposal.
- `annotate_warrant` overwrites the current version's `distillate_warrant`
  property with a valid digest.
- `annotate_warrant_bad_digest` writes a warrant text with a deliberately wrong
  digest, simulating an edit outside the tool.
- `tamper_source_digest` drops and recreates the `immutable_claims_UPDATE`
  trigger and rewrites the source payload's
  `metadata.source_snapshot_digest` to `'0' * 64`; the source raw text is
  unchanged.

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
| 18 | `ru-legacy-repair` | RU source A | legacy_propose, validate, accept, propose same text/anchors with W1 `ALREADY_RECORDED`, validate, accept | OK | ANCHORS, COMPRESSION | agent | true | show,audit,propose,accept,withdraw,dispute,resolve / validate | The runner:

- runs every case against both host trees in a subprocess;
- projects the final audit through `public_dto.project_tool` (the DTO is part
  of the test);
- compares `source_state`, `health`, `effective_origin`, the exact set of
  finding codes, `warrant_present`, `allowed_actions`, `blocked_actions` and
  `failed_reviews`;
- prints `gold corpus: N cases, exact N/N, recall X.XXX, precision X.XXX`;
- fails on any exact case mismatch; the aggregate is a report, not a threshold.

A separate real stdio MCP probe starts `scripts/dom_server.py` through
`mcp.client.stdio`, lists tools, audits a captured source, proposes with a
warrant and refuses a proposal without one. It skips only if the `mcp` package
is not importable.

## 7. Acceptance criteria

1. `propose` without a warrant refuses `PROPOSAL_INVALID(field="warrant")` and
   does not change the ledger.
2. A valid warrant is stored, shown per version, and bound to the review by
   `warrant_digest`; editing it makes the review stale and `accept` refuses.
   A warrant property whose digest does not match its text is refused at
   `validate`, and audit reports `WARRANT_DIGEST_MISMATCH`.
3. `audit` is read-only: claim and event counts are unchanged.
4. `audit` reads an archived source, reports `ATTENTION`, and still blocks
   `propose`/`validate`/`accept`/`withdraw`.
5. A tampered source digest is reported as `SOURCE_DIGEST_MISMATCH` and
   `BLOCKED`; a `basis_spans.candidate_digest` mismatch makes the review stale
   and audit reports `CANDIDATE_DIGEST_MISMATCH`.
6. The gold corpus is exact per case; all existing checks plus the new check are
   green in both trees.
7. `VERSION` is 0.2.5 in the root and both trees, dist is rebuilt, the local
   install target is updated including `.claude-plugin/plugin.json`, and the
   live MCP exposes `audit` and `warrant`.
8. Docs and limits are updated; shared files are byte-identical in both trees.

## 8. Risks

- A warrant can be fluent and false. Audit checks presence, shape and binding,
  not truth. The skill and docs say this explicitly; the corpus includes bad
  warrants and failed gates.
- `warrant` is a breaking change for `propose`. It is a minor version with a
  clear refusal and a legacy read path.
- `audit` could become a second validator. It only reads the stored review and
  never runs V1-V8.
- Scope creep. Audit is per-distillate; project-wide health, lifecycle and
  extractor interop are separate releases.
