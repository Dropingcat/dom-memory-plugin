"""AQ700 WU/Usage: claim@version -> WorkUnit -> artifact (commit) -> outcome.

The layer answers one question the claim ledger alone cannot: *what was a piece
of work for, which claims@version did it use and how, what did it produce, and
what confirmed it?*  A WorkUnit (``wu-<uuid4 hex>``) points at a plan item or a
claim, every ``claim_usages`` row names the exact claim version it took
(``claim_id`` + ``record_id`` + ``claim_version``) and the role it played,
``artifact_links`` ties commits/diffs/files/test reports to it, ``outcomes``
records the verification result and ``usage_transitions`` is the append-only
status history (no status column is ever updated).

Rows live in the same SQLite ledger as the claims (schema v6, see
``storage.py``).  Each row carries the event-chain anchor it was written
against (``anchor_seq``/``anchor_hash``) and a ``row_digest`` of its own
columns, so a WorkUnit row can be tied to the exact ledger head that admitted
it.  The tables are immutable: a correction is a new row, never an UPDATE.

Trust boundary: the caller is the launch identity (``principal`` / ``session``),
never an argument; the WorkUnit tables are only reachable through these tools.
"""
import re
import uuid
from datetime import datetime, timezone

from .dom_contract import digest
from . import claim_entry as ce

INTENTS = ('implement', 'fix', 'verify', 'refactor', 'investigate', 'document')
TARGET_KINDS = ('auto', 'plan_task', 'claim')
ROLES = ('requirement', 'constraint', 'design_basis', 'evidence', 'hypothesis',
         'verification_basis', 'context_only', 'contradiction')
NECESSITIES = ('required', 'supporting', 'optional', 'background')
EVIDENCE_LEVELS = ('observed', 'declared', 'reviewed', 'verified')
ARTIFACT_TYPES = ('commit', 'diff', 'file', 'test_report', 'build_log', 'benchmark')
RELATIONS = ('produced', 'modified', 'verified_by', 'documented_by')
OUTCOME_KINDS = ('tests_passed', 'build_ok', 'manual_check', 'benchmark', 'reasoning_review', 'none')
VERDICTS = ('pass', 'fail', 'partial', 'unknown')
RUNNERS = ('human', 'agent', 'ci')
DEGREES = ('full', 'partial')
MAX_TEXT_BYTES = 4096
MAX_TRACE_WUS = 200
OPEN_STATUS = 'open'
ACCEPTED_STATUS = 'accepted'


def _now():
    return datetime.now(timezone.utc).isoformat()


def _refuse(tool):
    return ce._denied_for(tool)


def _enum(value, allowed, field, tool):
    if type(value) is not str or value not in allowed:
        raise _refuse(tool)('INVALID_FIELD', field=field,
                            hint="'%s' is one of: %s." % (field, ', '.join(allowed)))
    return value


def _text(value, field, tool, required=True):
    if value is None and not required:
        return None
    if type(value) is not str or (required and not value.strip()):
        raise _refuse(tool)('INVALID_FIELD', field=field,
                            hint="'%s' must be a non-empty string of at most %d bytes." % (field, MAX_TEXT_BYTES))
    if len(value.encode('utf-8')) > MAX_TEXT_BYTES:
        raise _refuse(tool)('INVALID_FIELD', field=field,
                            hint="'%s' is longer than %d bytes; summarize it." % (field, MAX_TEXT_BYTES))
    return value


def _optional_str(value, field, tool):
    if value is None:
        return None
    return _text(value, field, tool)


def _anchor(c):
    """The event-chain head this row is written against (seq, event_hash)."""
    row = c.execute('SELECT COALESCE(MAX(seq),0) AS s FROM events').fetchone()
    seq = int(row['s'])
    if seq == 0:
        return 0, '0' * 64
    head = c.execute('SELECT event_hash FROM events WHERE seq=?', (seq,)).fetchone()
    return seq, head[0]


def _status_of(c, wu_id):
    row = c.execute('SELECT to_status FROM usage_transitions WHERE wu_id=? ORDER BY seq DESC LIMIT 1',
                    (wu_id,)).fetchone()
    return row[0] if row else OPEN_STATUS


def _wu_row(c, wu_id):
    if type(wu_id) is not str or not wu_id.strip():
        return None
    return c.execute('SELECT * FROM work_units WHERE wu_id=?', (wu_id.strip(),)).fetchone()


def _wu_view(row, work_status):
    return {'wu_id': row['wu_id'], 'target_kind': row['target_kind'],
            'plan_task_id': row['target_plan_task_id'], 'claim_id': row['target_claim_id'],
            'intent': row['intent'], 'actor_type': row['actor_type'], 'actor_id': row['actor_id'],
            'session_id': row['session_id'], 'repo_id': row['repo_id'], 'branch': row['branch'],
            'created_at': row['created_at'], 'manifest_sha256': row['manifest_sha256'],
            'work_status': work_status, 'anchor_seq': row['anchor_seq'],
            'anchor_hash': row['anchor_hash'], 'row_digest': row['row_digest']}


def _usage_view(row):
    return {'usage_id': row['usage_id'], 'wu_id': row['wu_id'], 'claim_id': row['claim_id'],
            'record_id': row['record_id'], 'claim_version': row['claim_version'], 'role': row['role'],
            'necessity': row['necessity'], 'evidence_level': row['evidence_level'],
            'created_at': row['created_at'], 'anchor_seq': row['anchor_seq'],
            'anchor_hash': row['anchor_hash'], 'row_digest': row['row_digest']}


def _artifact_view(row):
    return {'link_id': row['link_id'], 'wu_id': row['wu_id'], 'artifact_type': row['artifact_type'],
            'sha': row['sha'], 'path': row['path'], 'relation': row['relation'],
            'is_sync': bool(row['is_sync']), 'mixed_commit': bool(row['mixed_commit']),
            'created_at': row['created_at'], 'anchor_seq': row['anchor_seq'],
            'anchor_hash': row['anchor_hash'], 'row_digest': row['row_digest']}


def _outcome_view(row):
    return {'outcome_id': row['outcome_id'], 'wu_id': row['wu_id'], 'kind': row['kind'],
            'verdict': row['verdict'], 'evidence_hash': row['evidence_hash'], 'runner': row['runner'],
            'ran_at': row['ran_at'], 'created_at': row['created_at'],
            'anchor_seq': row['anchor_seq'], 'anchor_hash': row['anchor_hash'],
            'row_digest': row['row_digest']}


def _transition_view(row):
    return {'transition_id': row['transition_id'], 'wu_id': row['wu_id'], 'seq': row['seq'],
            'from_status': row['from_status'], 'to_status': row['to_status'], 'reason': row['reason'],
            'actor_id': row['actor_id'], 'at': row['at'], 'anchor_seq': row['anchor_seq'],
            'anchor_hash': row['anchor_hash'], 'row_digest': row['row_digest']}


# --------------------------------------------------------------- target ---
def _resolve_target(c, target, kind):
    """-> {'kind': 'claim'|'plan_task', 'id', 'branch', 'row'} or None."""
    claim_row = None
    if kind in ('auto', 'claim'):
        claim_row = c.execute('SELECT id, origin_branch, origin_version FROM claims WHERE id=?',
                              (target,)).fetchone()
    task_row = None
    if claim_row is None and kind in ('auto', 'plan_task'):
        from . import planning
        task_row = planning.resolve_task(c, target)
    if kind == 'claim':
        if claim_row is None:
            return None
        task_row = None
    if kind == 'plan_task' and task_row is None:
        return None
    if claim_row is not None:
        return {'kind': 'claim', 'id': claim_row['id'], 'branch': claim_row['origin_branch'], 'row': claim_row}
    if task_row is not None:
        return {'kind': 'plan_task', 'id': task_row['plan_task_id'], 'branch': task_row['branch'], 'row': task_row}
    return None


def _branch_for(svc, resolved, branch, tool):
    if branch is not None:
        _text(branch, 'branch', tool)
        if branch not in svc.context.branches:
            svc.scope(branch)  # raises UNKNOWN_BRANCH with the declared list
        return branch
    branch = resolved['branch']
    if not branch:
        raise _refuse(tool)('INVALID_FIELD', field='branch',
                            hint='This plan item has no allocated branch yet; pass branch explicitly.')
    return branch


def _open_wu(c, resolved, intent):
    """An open WU of the same target and intent, if one is already recorded."""
    if resolved['kind'] == 'claim':
        rows = c.execute("SELECT * FROM work_units WHERE target_kind='claim' AND target_claim_id=? AND intent=? "
                         "ORDER BY created_at DESC", (resolved['id'], intent)).fetchall()
    else:
        rows = c.execute("SELECT * FROM work_units WHERE target_kind='plan_task' AND target_plan_task_id=? AND intent=? "
                         "ORDER BY created_at DESC", (resolved['id'], intent)).fetchall()
    for row in rows:
        if _status_of(c, row['wu_id']) != ACCEPTED_STATUS:
            return row
    return None


# ----------------------------------------------------------------- write ---
def work_begin(svc, target, intent, target_kind='auto', branch=None, repo_id=None,
               manifest_sha256=None):
    """Open a WorkUnit for a plan item or a claim: what the work is for."""
    tool = 'dom_work_begin'
    Denied = _refuse(tool)
    ce._lite_only(svc)
    svc.scope()
    svc.capability('submit')
    svc.ready()
    _text(target, 'target', tool)
    _enum(intent, INTENTS, 'intent', tool)
    kind = 'auto' if target_kind is None else target_kind
    _enum(kind, TARGET_KINDS, 'target_kind', tool)
    repo_id = _optional_str(repo_id, 'repo_id', tool)
    manifest_sha256 = _optional_str(manifest_sha256, 'manifest_sha256', tool)
    if manifest_sha256 is not None and not re.fullmatch(r'[0-9a-fA-F]{64}', manifest_sha256):
        raise Denied('INVALID_FIELD', field='manifest_sha256',
                     hint="'manifest_sha256' is the 64-hex digest of the change manifest.")
    target = target.strip()
    with svc.store.transaction() as c:
        resolved = _resolve_target(c, target, kind)
        if resolved is None:
            raise Denied('INVALID_FIELD', field='target',
                         hint="'target' is a claim_id (dom_find) or a plan item (id, path П1.2 or branch code); "
                              "pass target_kind to be explicit.")
        use_branch = _branch_for(svc, resolved, branch, tool)
        if resolved['kind'] == 'claim' and resolved['branch'] not in svc.context.branches:
            raise Denied('SCOPE_DENIED')
        existing = _open_wu(c, resolved, intent)
        if existing is not None:
            steps = [{'tool': 'dom_work_use', 'arguments': {'wu_id': existing['wu_id'], 'claim_id': '<claim_id>',
                                                            'role': 'requirement', 'necessity': 'required'},
                      'why': 'record what this work takes from the ledger'},
                     {'tool': 'dom_work_close', 'arguments': {'wu_id': existing['wu_id'], 'degree': 'full',
                                                              'reason': '<why it is done>'},
                      'why': 'accept the work after its artifacts and outcome are recorded'}]
            return dict({'status': 'ALREADY_OPENED', 'simulated': True},
                        **_wu_view(existing, _status_of(c, existing['wu_id'])), next_steps=steps)
        wu_id = 'wu-' + uuid.uuid4().hex
        anchor_seq, anchor_hash = _anchor(c)
        row = {'wu_id': wu_id, 'target_kind': resolved['kind'],
               'target_plan_task_id': resolved['id'] if resolved['kind'] == 'plan_task' else None,
               'target_claim_id': resolved['id'] if resolved['kind'] == 'claim' else None,
               'intent': intent, 'actor_type': 'agent', 'actor_id': svc.context.principal,
               'session_id': svc.session, 'repo_id': repo_id, 'branch': use_branch,
               'created_at': _now(), 'manifest_sha256': manifest_sha256,
               'anchor_seq': anchor_seq, 'anchor_hash': anchor_hash}
        row['row_digest'] = digest(row)
        c.execute('INSERT INTO work_units(wu_id,target_kind,target_plan_task_id,target_claim_id,intent,actor_type,'
                  'actor_id,session_id,repo_id,branch,created_at,manifest_sha256,anchor_seq,anchor_hash,row_digest) '
                  'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (row['wu_id'], row['target_kind'], row['target_plan_task_id'], row['target_claim_id'],
                   row['intent'], row['actor_type'], row['actor_id'], row['session_id'], row['repo_id'],
                   row['branch'], row['created_at'], row['manifest_sha256'], row['anchor_seq'],
                   row['anchor_hash'], row['row_digest']))
        steps = [{'tool': 'dom_work_use', 'arguments': {'wu_id': wu_id, 'claim_id': '<claim_id>',
                                                        'role': 'requirement', 'necessity': 'required'},
                  'why': 'name every claim@version the work took and the role it played'},
                 {'tool': 'dom_work_artifact', 'arguments': {'wu_id': wu_id, 'artifact_type': 'commit',
                                                             'sha': '<commit sha>', 'relation': 'produced'},
                  'why': 'tie the commit (or diff/report) to this WorkUnit'},
                 {'tool': 'dom_work_outcome', 'arguments': {'wu_id': wu_id, 'kind': 'tests_passed', 'verdict': 'pass'},
                  'why': 'record what confirmed the work'},
                 {'tool': 'dom_work_close', 'arguments': {'wu_id': wu_id, 'degree': 'full',
                                                          'reason': '<why it is done>'},
                  'why': 'accept the work: appends an accepted transition'}]
        return dict({'status': 'WU_OPENED', 'simulated': True}, **_wu_view(row, OPEN_STATUS), next_steps=steps)


def work_use(svc, wu_id, claim_id, role, necessity='required', evidence_level=None):
    """Name one claim@version the WorkUnit used and the role it played."""
    tool = 'dom_work_use'
    Denied = _refuse(tool)
    ce._lite_only(svc)
    svc.scope()
    svc.capability('submit')
    svc.ready()
    _text(wu_id, 'wu_id', tool)
    _text(claim_id, 'claim_id', tool)
    _enum(role, ROLES, 'role', tool)
    _enum(necessity, NECESSITIES, 'necessity', tool)
    if evidence_level is not None:
        _enum(evidence_level, EVIDENCE_LEVELS, 'evidence_level', tool)
    with svc.store.transaction() as c:
        wu = _wu_row(c, wu_id)
        if wu is None:
            raise Denied('INVALID_FIELD', field='wu_id', hint='No WorkUnit with this id (dom_work_begin / dom_work_status).')
        if _status_of(c, wu['wu_id']) == ACCEPTED_STATUS:
            raise Denied('INVALID_FIELD', field='wu_id',
                         hint='This WorkUnit is already accepted; begin a new WorkUnit for further work.')
        claim_row = c.execute('SELECT id, origin_branch FROM claims WHERE id=?', (claim_id,)).fetchone()
        if claim_row is None:
            raise Denied('NO_SUCH_CLAIM', field='claim_id')
        if claim_row['origin_branch'] not in svc.context.branches:
            raise Denied('SCOPE_DENIED')
        info = ce._claim_info(svc, c, claim_row['id'])
        level = evidence_level or ('reviewed' if info['review_level'] == 'independent' else 'declared')
        existing = c.execute('SELECT * FROM claim_usages WHERE wu_id=? AND claim_id=? AND role=?',
                             (wu['wu_id'], claim_row['id'], role)).fetchone()
        if existing is not None:
            steps = [{'tool': 'dom_work_trace', 'arguments': {'target': claim_row['id']},
                      'why': 'read the typed usage edges of this claim'}]
            return dict({'status': 'ALREADY_RECORDED', 'simulated': True},
                        **_usage_view(existing), next_steps=steps)
        anchor_seq, anchor_hash = _anchor(c)
        row = {'usage_id': 'use-' + uuid.uuid4().hex, 'wu_id': wu['wu_id'],
               'claim_id': claim_row['id'], 'record_id': info['record_id'],
               'claim_version': info['version'], 'role': role, 'necessity': necessity,
               'evidence_level': level, 'created_at': _now(),
               'anchor_seq': anchor_seq, 'anchor_hash': anchor_hash}
        row['row_digest'] = digest(row)
        c.execute('INSERT INTO claim_usages(usage_id,wu_id,claim_id,record_id,claim_version,role,necessity,'
                  'evidence_level,created_at,anchor_seq,anchor_hash,row_digest) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                  (row['usage_id'], row['wu_id'], row['claim_id'], row['record_id'], row['claim_version'],
                   row['role'], row['necessity'], row['evidence_level'], row['created_at'],
                   row['anchor_seq'], row['anchor_hash'], row['row_digest']))
        steps = [{'tool': 'dom_work_artifact', 'arguments': {'wu_id': wu['wu_id'], 'artifact_type': 'commit',
                                                             'sha': '<commit sha>', 'relation': 'produced'},
                  'why': 'tie what the work produced to the claims it used'},
                 {'tool': 'dom_work_trace', 'arguments': {'target': wu['wu_id']},
                  'why': 'read the typed edges: claim@version -> WU -> artifact -> outcome'}]
        return dict({'status': 'USAGE_ADDED', 'simulated': True}, **_usage_view(row), next_steps=steps)


def work_artifact(svc, wu_id, artifact_type, sha=None, path=None, relation='produced',
                  is_sync=False, mixed_commit=False):
    """Tie a commit/diff/file/report to the WorkUnit."""
    tool = 'dom_work_artifact'
    Denied = _refuse(tool)
    ce._lite_only(svc)
    svc.scope()
    svc.capability('submit')
    svc.ready()
    _text(wu_id, 'wu_id', tool)
    _enum(artifact_type, ARTIFACT_TYPES, 'artifact_type', tool)
    _enum(relation, RELATIONS, 'relation', tool)
    sha = _optional_str(sha, 'sha', tool)
    path = _optional_str(path, 'path', tool)
    if not (sha and sha.strip()) and not (path and path.strip()):
        raise Denied('MISSING_FIELD', field='sha',
                     hint="'sha' or 'path' is required: an artifact link names what it points at.")
    if type(is_sync) is not bool or type(mixed_commit) is not bool:
        raise Denied('INVALID_FIELD', field='is_sync' if type(is_sync) is not bool else 'mixed_commit')
    sha = sha.strip() if sha else ''
    path = path.strip() if path else ''
    with svc.store.transaction() as c:
        wu = _wu_row(c, wu_id)
        if wu is None:
            raise Denied('INVALID_FIELD', field='wu_id', hint='No WorkUnit with this id (dom_work_begin / dom_work_status).')
        if _status_of(c, wu['wu_id']) == ACCEPTED_STATUS:
            raise Denied('INVALID_FIELD', field='wu_id',
                         hint='This WorkUnit is already accepted; begin a new WorkUnit for further work.')
        existing = c.execute('SELECT * FROM artifact_links WHERE wu_id=? AND artifact_type=? AND sha=? AND path=? '
                             'AND relation=?', (wu['wu_id'], artifact_type, sha, path, relation)).fetchone()
        if existing is not None:
            return dict({'status': 'ALREADY_RECORDED', 'simulated': True}, **_artifact_view(existing),
                        next_steps=[{'tool': 'dom_work_outcome',
                                     'arguments': {'wu_id': wu['wu_id'], 'kind': 'tests_passed', 'verdict': 'pass'},
                                     'why': 'record what confirmed the work'}])
        anchor_seq, anchor_hash = _anchor(c)
        row = {'link_id': 'art-' + uuid.uuid4().hex, 'wu_id': wu['wu_id'],
               'artifact_type': artifact_type, 'sha': sha, 'path': path, 'relation': relation,
               'is_sync': 1 if is_sync else 0, 'mixed_commit': 1 if mixed_commit else 0,
               'created_at': _now(), 'anchor_seq': anchor_seq, 'anchor_hash': anchor_hash}
        row['row_digest'] = digest(row)
        c.execute('INSERT INTO artifact_links(link_id,wu_id,artifact_type,sha,path,relation,is_sync,mixed_commit,'
                  'created_at,anchor_seq,anchor_hash,row_digest) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                  (row['link_id'], row['wu_id'], row['artifact_type'], row['sha'], row['path'], row['relation'],
                   row['is_sync'], row['mixed_commit'], row['created_at'], row['anchor_seq'],
                   row['anchor_hash'], row['row_digest']))
        view = _artifact_view(row)
        view['is_sync'] = is_sync
        view['mixed_commit'] = mixed_commit
        return dict({'status': 'ARTIFACT_LINKED', 'simulated': True}, **view,
                    next_steps=[{'tool': 'dom_work_outcome',
                                 'arguments': {'wu_id': wu['wu_id'], 'kind': 'tests_passed', 'verdict': 'pass'},
                                 'why': 'record what confirmed the work (kind/verdict, optional evidence hash)'}])


def work_outcome(svc, wu_id, kind, verdict, evidence_hash=None, runner=None, ran_at=None):
    """Record the outcome that confirmed (or failed) the WorkUnit."""
    tool = 'dom_work_outcome'
    Denied = _refuse(tool)
    ce._lite_only(svc)
    svc.scope()
    svc.capability('submit')
    svc.ready()
    _text(wu_id, 'wu_id', tool)
    _enum(kind, OUTCOME_KINDS, 'kind', tool)
    _enum(verdict, VERDICTS, 'verdict', tool)
    evidence_hash = _optional_str(evidence_hash, 'evidence_hash', tool)
    if runner is not None:
        _enum(runner, RUNNERS, 'runner', tool)
    ran_at = _optional_str(ran_at, 'ran_at', tool) or _now()
    with svc.store.transaction() as c:
        wu = _wu_row(c, wu_id)
        if wu is None:
            raise Denied('INVALID_FIELD', field='wu_id', hint='No WorkUnit with this id (dom_work_begin / dom_work_status).')
        if _status_of(c, wu['wu_id']) == ACCEPTED_STATUS:
            raise Denied('INVALID_FIELD', field='wu_id',
                         hint='This WorkUnit is already accepted; begin a new WorkUnit for further work.')
        anchor_seq, anchor_hash = _anchor(c)
        row = {'outcome_id': 'out-' + uuid.uuid4().hex, 'wu_id': wu['wu_id'], 'kind': kind,
               'verdict': verdict, 'evidence_hash': evidence_hash, 'runner': runner or 'agent',
               'ran_at': ran_at, 'created_at': _now(), 'anchor_seq': anchor_seq, 'anchor_hash': anchor_hash}
        row['row_digest'] = digest(row)
        c.execute('INSERT INTO outcomes(outcome_id,wu_id,kind,verdict,evidence_hash,runner,ran_at,created_at,'
                  'anchor_seq,anchor_hash,row_digest) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                  (row['outcome_id'], row['wu_id'], row['kind'], row['verdict'], row['evidence_hash'],
                   row['runner'], row['ran_at'], row['created_at'], row['anchor_seq'],
                   row['anchor_hash'], row['row_digest']))
        steps = [{'tool': 'dom_work_trace', 'arguments': {'target': wu['wu_id']},
                  'why': 'read the full chain: usages, artifacts and this outcome as typed edges'},
                 {'tool': 'dom_work_close', 'arguments': {'wu_id': wu['wu_id'], 'degree': 'full',
                                                          'reason': '<why the work is done>'},
                  'why': "accept the work; degree='full' needs at least one artifact and one outcome"}]
        return dict({'status': 'OUTCOME_RECORDED', 'simulated': True}, **_outcome_view(row), next_steps=steps)


def work_close(svc, wu_id, degree, reason):
    """Append the transition to ``accepted`` (the WU row itself is never edited)."""
    tool = 'dom_work_close'
    Denied = _refuse(tool)
    ce._lite_only(svc)
    svc.scope()
    svc.capability('submit')
    svc.ready()
    _text(wu_id, 'wu_id', tool)
    _enum(degree, DEGREES, 'degree', tool)
    _text(reason, 'reason', tool)
    with svc.store.transaction() as c:
        wu = _wu_row(c, wu_id)
        if wu is None:
            raise Denied('INVALID_FIELD', field='wu_id', hint='No WorkUnit with this id (dom_work_begin / dom_work_status).')
        status = _status_of(c, wu['wu_id'])
        if status == ACCEPTED_STATUS:
            raise Denied('INVALID_FIELD', field='wu_id', hint='This WorkUnit is already accepted; close is appended once.')
        usages = c.execute('SELECT COUNT(*) FROM claim_usages WHERE wu_id=?', (wu['wu_id'],)).fetchone()[0]
        artifacts = c.execute('SELECT COUNT(*) FROM artifact_links WHERE wu_id=?', (wu['wu_id'],)).fetchone()[0]
        outcomes = c.execute('SELECT COUNT(*) FROM outcomes WHERE wu_id=?', (wu['wu_id'],)).fetchone()[0]
        if usages == 0:
            raise Denied('INVALID_FIELD', field='wu_id',
                         hint='A WorkUnit with no claim usage cannot be accepted: record what it used (dom_work_use) first.')
        if degree == 'full' and (artifacts == 0 or outcomes == 0):
            raise Denied('INVALID_FIELD', field='degree',
                         hint="degree='full' needs at least one artifact link and one outcome; record them, "
                              "or use degree='partial' and name what is missing in reason.")
        seq = c.execute('SELECT COALESCE(MAX(seq),0)+1 FROM usage_transitions WHERE wu_id=?',
                        (wu['wu_id'],)).fetchone()[0]
        anchor_seq, anchor_hash = _anchor(c)
        row = {'transition_id': 'tr-' + uuid.uuid4().hex, 'wu_id': wu['wu_id'], 'seq': seq,
               'from_status': status, 'to_status': ACCEPTED_STATUS,
               # degree is a property of the acceptance, kept with the reason.
               'reason': 'degree=%s; %s' % (degree, reason), 'actor_id': svc.context.principal,
               'at': _now(), 'anchor_seq': anchor_seq, 'anchor_hash': anchor_hash}
        row['row_digest'] = digest(row)
        c.execute('INSERT INTO usage_transitions(transition_id,wu_id,seq,from_status,to_status,reason,actor_id,at,'
                  'anchor_seq,anchor_hash,row_digest) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                  (row['transition_id'], row['wu_id'], row['seq'], row['from_status'], row['to_status'],
                   row['reason'], row['actor_id'], row['at'], row['anchor_seq'], row['anchor_hash'],
                   row['row_digest']))
        view = _transition_view(row)
        view['degree'] = degree
        steps = [{'tool': 'dom_work_trace', 'arguments': {'target': wu['wu_id']},
                  'why': 'the accepted chain stays readable: claim@version -> WU -> artifact -> outcome'}]
        return dict({'status': 'WORK_CLOSED', 'simulated': True}, **view,
                    missing=[] if (artifacts and outcomes) else
                    [name for name, n in (('artifact', artifacts), ('outcome', outcomes)) if n == 0],
                    next_steps=steps)


# ------------------------------------------------------------------ read ---
def work_trace(svc, target, depth=2):
    """Typed retrieval around a target: claims@version, WU, artifacts, outcomes."""
    tool = 'dom_work_trace'
    Denied = _refuse(tool)
    svc.scope()
    svc.ready()
    _text(target, 'target', tool)
    if type(depth) is not int or not 1 <= depth <= 5:
        raise Denied('INVALID_FIELD', field='depth', hint="'depth' is an integer 1..5 (default 2).")
    target = target.strip()
    with svc.store.read() as c:
        seed = []
        wu = _wu_row(c, target)
        target_info = None
        if wu is not None:
            seed = [wu['wu_id']]
            target_info = {'kind': 'work_unit', 'id': wu['wu_id'], 'branch': wu['branch']}
        else:
            resolved = _resolve_target(c, target, 'auto')
            if resolved is None:
                raise Denied('INVALID_FIELD', field='target',
                             hint="'target' is a WorkUnit id (wu-...), a claim_id or a plan item (id/path/branch code).")
            target_info = {'kind': resolved['kind'], 'id': resolved['id'], 'branch': resolved['branch']}
            if resolved['kind'] == 'claim':
                rows = c.execute('SELECT DISTINCT wu_id FROM claim_usages WHERE claim_id=? OR record_id=?',
                                 (resolved['id'], resolved['id'])).fetchall()
            else:
                rows = c.execute('SELECT wu_id FROM work_units WHERE target_plan_task_id=?',
                                 (resolved['id'],)).fetchall()
            seed = [r[0] for r in rows]
        known = set(seed)
        for _ in range(depth - 1):
            if not known:
                break
            marks = ','.join('?' * len(known))
            more = [r[0] for r in c.execute(
                'SELECT DISTINCT wu_id FROM claim_usages WHERE wu_id NOT IN (%s) AND claim_id IN '
                '(SELECT claim_id FROM claim_usages WHERE wu_id IN (%s))' % (marks, marks),
                list(known) + list(known))]
            known.update(more)
        total = len(known)
        known = sorted(known)[:MAX_TRACE_WUS]
        truncated = total > len(known)
        if not known:
            return {'status': 'WORK_TRACE', 'simulated': True, 'target': target_info, 'depth': depth,
                    'work_units': [], 'usages': [], 'artifacts': [], 'outcomes': [], 'transitions': [],
                    'edges': [], 'truncated': False,
                    'next_steps': [{'tool': 'dom_work_begin',
                                    'arguments': {'target': target, 'intent': 'investigate'},
                                    'why': 'no WorkUnit points at this target yet'}]}
        marks = ','.join('?' * len(known))
        wus = {r['wu_id']: r for r in c.execute('SELECT * FROM work_units WHERE wu_id IN (%s)' % marks, known)}
        usages = c.execute('SELECT * FROM claim_usages WHERE wu_id IN (%s) ORDER BY created_at, usage_id' % marks,
                           known).fetchall()
        artifacts = c.execute('SELECT * FROM artifact_links WHERE wu_id IN (%s) ORDER BY created_at, link_id' % marks,
                              known).fetchall()
        outcomes = c.execute('SELECT * FROM outcomes WHERE wu_id IN (%s) ORDER BY created_at, outcome_id' % marks,
                             known).fetchall()
        transitions = c.execute('SELECT * FROM usage_transitions WHERE wu_id IN (%s) ORDER BY wu_id, seq' % marks,
                                known).fetchall()
        edges = []
        for row in usages:
            edges.append({'from': 'claim:%s@v%d' % (row['claim_id'], row['claim_version']),
                          'relation': row['role'], 'to': 'wu:' + row['wu_id'], 'kind': 'usage',
                          'evidence_level': row['evidence_level']})
        for row in artifacts:
            target_ref = '%s:%s' % (row['artifact_type'], row['sha'] or row['path'])
            edges.append({'from': 'wu:' + row['wu_id'], 'relation': row['relation'], 'to': target_ref,
                          'kind': 'artifact', 'evidence_level': None})
        for row in outcomes:
            edges.append({'from': 'wu:' + row['wu_id'], 'relation': 'outcome',
                          'to': '%s:%s' % (row['kind'], row['verdict']), 'kind': 'outcome',
                          'evidence_level': None})
        for row in transitions:
            edges.append({'from': 'wu:%s:%s' % (row['wu_id'], row['from_status']),
                          'relation': 'transition', 'to': row['to_status'], 'kind': 'transition',
                          'evidence_level': None})
        return {'status': 'WORK_TRACE', 'simulated': True, 'target': target_info, 'depth': depth,
                'work_units': [_wu_view(wus[key], _status_of(c, key)) for key in known if key in wus],
                'usages': [_usage_view(r) for r in usages],
                'artifacts': [_artifact_view(r) for r in artifacts],
                'outcomes': [_outcome_view(r) for r in outcomes],
                'transitions': [_transition_view(r) for r in transitions],
                'edges': edges, 'truncated': truncated,
                'next_steps': [{'tool': 'dom_work_status', 'arguments': {},
                                'why': 'open WorkUnits and commits that are not attributed to any claim'}]}


def work_status(svc, check_every=10, branch=None):
    """Open WorkUnits and commit links that carry no claim usage."""
    tool = 'dom_work_status'
    Denied = _refuse(tool)
    svc.scope(branch)
    svc.ready()
    if type(check_every) is not int or not 1 <= check_every <= 1000:
        raise Denied('INVALID_FIELD', field='check_every', hint="'check_every' is an integer 1..1000 (default 10).")
    with svc.store.read() as c:
        if branch is None:
            rows = c.execute('SELECT * FROM work_units ORDER BY created_at, wu_id').fetchall()
        else:
            rows = c.execute('SELECT * FROM work_units WHERE branch=? ORDER BY created_at, wu_id', (branch,)).fetchall()
        open_rows = [r for r in rows if _status_of(c, r['wu_id']) != ACCEPTED_STATUS]
        commits = c.execute(
            "SELECT a.*, w.target_kind, w.target_plan_task_id, w.target_claim_id FROM artifact_links a "
            "JOIN work_units w ON w.wu_id=a.wu_id WHERE a.artifact_type='commit' "
            "AND NOT EXISTS (SELECT 1 FROM claim_usages u WHERE u.wu_id=a.wu_id)"
            + ('' if branch is None else ' AND w.branch=?')
            + " ORDER BY a.created_at, a.link_id",
            ([] if branch is None else [branch])).fetchall()
        committed = c.execute(
            "SELECT COUNT(*) FROM artifact_links a JOIN work_units w ON w.wu_id=a.wu_id "
            "WHERE a.artifact_type='commit'" + ('' if branch is None else ' AND w.branch=?'),
            ([] if branch is None else [branch])).fetchone()[0]
        open_count = len(open_rows)
        unattributed = [{'link_id': r['link_id'], 'wu_id': r['wu_id'], 'sha': r['sha'], 'path': r['path'],
                         'relation': r['relation'], 'created_at': r['created_at'],
                         'target_kind': r['target_kind'],
                         'target_id': r['target_claim_id'] or r['target_plan_task_id']} for r in commits]
        return {'status': 'WORK_STATUS', 'simulated': True, 'branch': branch,
                'open_count': open_count,
                'open_work_units': [_wu_view(r, _status_of(c, r['wu_id'])) for r in open_rows],
                'committed_count': committed,
                'unattributed_commits': unattributed,
                'check_every': check_every,
                'review_due': open_count >= check_every,
                'next_steps': ([{'tool': 'dom_work_close',
                                 'arguments': {'wu_id': open_rows[0]['wu_id'], 'degree': 'full',
                                               'reason': '<why the work is done>'},
                                 'why': 'an open WorkUnit waits for its artifacts, outcome and acceptance'}]
                               if open_rows else
                               [{'tool': 'dom_work_begin', 'arguments': {'target': '<plan item or claim_id>',
                                                                         'intent': 'implement'},
                                 'why': 'no open WorkUnit: open one before the next change'}])}
