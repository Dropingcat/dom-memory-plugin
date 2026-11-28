"""AQ700 WU/Usage: V6 tables + 7 MCP tools for claim@version -> WorkUnit ->
artifact (commit) -> outcome traceability.

    python -B tests/check_wu.py

Checks (7):
  1  fresh store -> user_version == SCHEMA_VERSION (v6) and the five v6 tables
     exist; the v5 tables are still there (additive migration)
  2  dom_work_begin on a claim -> WU_OPENED, repeating it -> ALREADY_OPENED
  3  three claim_usages (requirement A@v3, design_basis B@v1, constraint C@v2)
     store the exact claim@version; an identical usage -> ALREADY_RECORDED
  4  two artifact_links (commit + test_report) with typed relation/flags
  5  one outcome (tests_passed/pass) is recorded with its anchor
  6  dom_work_close -> accepted transition (seq 1, WU row immutable); a second
     close is refused and the WU tables refuse UPDATE
  7  dom_work_trace by claim and by wu_id returns typed edges; dom_work_status
     (also filtered by branch) shows no open WU and no unattributed commit;
     the event chain stays CHAIN_OK
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# The repo keeps two self-contained host trees: opencode/ (mockup/ + tests/) and
# claude/ (mockup/ at its root).  The same check runs in both.
PACKAGE_DIR = REPO / 'opencode'
if not (PACKAGE_DIR / 'mockup').is_dir():
    PACKAGE_DIR = REPO
sys.path.insert(0, str(PACKAGE_DIR))

# ``mcp`` is an optional runtime dependency (absent on a bare interpreter): the
# same minimal typed stand-in the other MCP registration checks install, so the
# transport path (signature -> handler -> public record) can be exercised here.
try:
    import mcp  # noqa: F401
except ImportError:
    import types as pytypes
    mcp = pytypes.ModuleType('mcp')
    mcp_types = pytypes.ModuleType('mcp.types')

    class Tool(object):
        def __init__(self, name=None, description=None, inputSchema=None):
            self.name, self.description, self.inputSchema = name, description, inputSchema

    class TextContent(object):
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    class CallToolResult(object):
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    mcp_types.Tool, mcp_types.TextContent, mcp_types.CallToolResult = Tool, TextContent, CallToolResult
    mcp.types = mcp_types
    mcp_server = pytypes.ModuleType('mcp.server')
    mcp_server.__path__ = []
    lowlevel = pytypes.ModuleType('mcp.server.lowlevel')

    class Server(object):
        def __init__(self, *args, **kwargs):
            pass

    class NotificationOptions(object):
        pass

    lowlevel.Server, lowlevel.NotificationOptions = Server, NotificationOptions
    models = pytypes.ModuleType('mcp.server.models')

    class InitializationOptions(object):
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    models.InitializationOptions = InitializationOptions
    stdio = pytypes.ModuleType('mcp.server.stdio')

    async def stdio_server():
        return None

    stdio.stdio_server = stdio_server
    for name, module in {'mcp': mcp, 'mcp.types': mcp_types, 'mcp.server': mcp_server,
                         'mcp.server.lowlevel': lowlevel, 'mcp.server.models': models,
                         'mcp.server.stdio': stdio}.items():
        sys.modules[name] = module

from mockup.admission import Service, verify_chain  # noqa: E402
from mockup.dom_contract import digest  # noqa: E402
from mockup import public_dto  # noqa: E402
from mockup import server as server_mod  # noqa: E402
from mockup.paths import runtime_root  # noqa: E402
from mockup.storage import SCHEMA_VERSION, IMMUTABLE  # noqa: E402

V6_TABLES = ('work_units', 'claim_usages', 'artifact_links', 'outcomes', 'usage_transitions')
V5_TABLES = ('claim_sessions', 'read_receipts')


def _con(svc):
    con = sqlite3.connect(str(svc.store.path))
    con.row_factory = sqlite3.Row
    return con


def _pass(name):
    print('  PASS %s' % name)


def main() -> int:
    saved = {key: os.environ.get(key) for key in ('DOM_SESSION', 'DOM_SESSION_SOURCE', 'DOM_ORIGIN')}
    roots = []
    try:
        os.environ['DOM_SESSION'] = 'ses_aq700_wu'
        os.environ['DOM_SESSION_SOURCE'] = 'check'
        os.environ['DOM_ORIGIN'] = 'check'
        token = uuid.uuid4().hex[:12]

        tmp = runtime_root() / ('dom-wu-%s' % uuid.uuid4().hex[:12])
        tmp.mkdir(parents=True)
        roots.append(tmp)
        svc = Service(tmp, profile='lite', review_mode='auto')
        started = svc.start(request='AQ700 WU check request %s' % token)
        assert started['status'] == 'STARTED', started
        root_id = started['root']['request_claim_id']

        first = svc.claim(branch='main', type='decision', text='Use the WU/Usage layer %s' % token,
                          rationale='traceability of claims in commits')
        assert first['status'] == 'CLAIM_ADMITTED', first
        # A@v3: the same claim is refined twice; every version keeps its own id.
        second = svc.update(first['claim_id'], 'Use the WU/Usage layer (iteration 2) %s' % token,
                            'second version of the decision')
        assert second['status'] == 'CLAIM_UPDATED', second
        third = svc.update(second['new_claim_id'], 'Use the WU/Usage layer (iteration 3) %s' % token,
                           'third version of the decision')
        assert third['status'] == 'CLAIM_UPDATED' and third['version'] == 3, third
        design = svc.claim(branch='main', type='text', text='Every change names its claims %s' % token)
        assert design['status'] == 'CLAIM_ADMITTED', design
        constraint = svc.claim(branch='main', type='text', text='The tally must stay append-only %s' % token)
        assert constraint['status'] == 'CLAIM_ADMITTED', constraint
        constraint2 = svc.update(constraint['claim_id'], 'The tally must stay append-only (v2) %s' % token,
                                 'the constraint is tightened')
        assert constraint2['status'] == 'CLAIM_UPDATED' and constraint2['version'] == 2, constraint2

        # ---------------------------------------------------------- 1 schema --
        con = _con(svc)
        try:
            version = con.execute('PRAGMA user_version').fetchone()[0]
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            ledgers = {r[0] for r in con.execute('SELECT version FROM schema_migrations')}
            v5_columns = {column: {r[1] for r in con.execute('PRAGMA table_info(' + column + ')')}
                          for column in V5_TABLES}
        finally:
            con.close()
        assert version == SCHEMA_VERSION == 6, (version, SCHEMA_VERSION)
        assert set(V6_TABLES) <= tables, sorted(set(V6_TABLES) - tables)
        assert set(V6_TABLES) <= set(IMMUTABLE), sorted(set(V6_TABLES) - set(IMMUTABLE))
        assert set(V5_TABLES) <= tables, sorted(set(V5_TABLES) - tables)
        assert {'created_at', 'session_source', 'db_realpath'} <= v5_columns['claim_sessions']
        assert {'claim_id', 'session_id', 'chain_head'} <= v5_columns['read_receipts']
        assert {5, 6} <= ledgers, ledgers
        _pass('v6 schema: user_version=%d, 5 v6 tables, v5 tables and ledger rows intact' % version)

        # The v6 migration is additive on a live v5 database: it recreates the
        # five tables and raises user_version without touching v5 data.
        con = _con(svc)
        try:
            con.execute('PRAGMA foreign_keys=OFF')
            for table in reversed(V6_TABLES):
                con.execute('DROP TABLE ' + table)
            con.execute('PRAGMA user_version=5')
        finally:
            con.close()
        assert svc.store.migrate() is True
        con = _con(svc)
        try:
            migrated = con.execute('PRAGMA user_version').fetchone()[0]
            migrated_tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
        assert migrated == SCHEMA_VERSION and set(V6_TABLES) <= migrated_tables, (migrated, migrated_tables)
        _pass('store.migrate(): a v5 database gains the 5 v6 tables and user_version=%d' % migrated)

        # ------------------------------------------------------- 2 begin WU --
        target = first['claim_id']  # the record's first version; the usage names the current one
        begin = svc.work_begin(target, 'implement', target_kind='claim', repo_id='local:wu-check')
        assert begin['status'] == 'WU_OPENED', begin
        wu = begin['wu_id']
        assert wu.startswith('wu-') and begin['claim_id'] == target and begin['work_status'] == 'open', begin
        again = svc.work_begin(target, 'implement', target_kind='claim', repo_id='local:wu-check')
        assert again['status'] == 'ALREADY_OPENED' and again['wu_id'] == wu, again
        _pass('dom_work_begin -> WU_OPENED; same target+intent -> ALREADY_OPENED (%s)' % wu[:12])

        # ------------------------------------------------------- 3 usages ---
        usage1 = svc.work_use(wu, third['new_claim_id'], 'requirement', 'required')       # A@v3
        usage2 = svc.work_use(wu, design['claim_id'], 'design_basis', 'supporting')        # B@v1
        usage3 = svc.work_use(wu, constraint2['new_claim_id'], 'constraint', 'required')   # C@v2
        for usage in (usage1, usage2, usage3):
            assert usage['status'] == 'USAGE_ADDED', usage
        assert (usage1['claim_version'], usage2['claim_version'], usage3['claim_version']) == (3, 1, 2)
        assert usage1['record_id'] == first['claim_id'] and usage1['claim_id'] == third['new_claim_id']
        assert usage2['record_id'] == design['claim_id'] and usage3['record_id'] == constraint['claim_id']
        assert usage1['evidence_level'] in ('declared', 'reviewed'), usage1
        duplicate = svc.work_use(wu, third['new_claim_id'], 'requirement', 'required')
        assert duplicate['status'] == 'ALREADY_RECORDED' and duplicate['usage_id'] == usage1['usage_id'], duplicate
        _pass('dom_work_use: requirement A@v3, design_basis B@v1, constraint C@v2; duplicate -> ALREADY_RECORDED')

        # ----------------------------------------------------- 4 artifacts --
        commit_sha = 'a' * 40
        commit_link = svc.work_artifact(wu, 'commit', sha=commit_sha, relation='produced', is_sync=True)
        report_link = svc.work_artifact(wu, 'test_report', sha='b' * 64, path='tests/check_wu.py',
                                        relation='verified_by')
        assert commit_link['status'] == 'ARTIFACT_LINKED' and commit_link['is_sync'] is True, commit_link
        assert report_link['status'] == 'ARTIFACT_LINKED' and report_link['path'] == 'tests/check_wu.py'
        duplicate = svc.work_artifact(wu, 'commit', sha=commit_sha, relation='produced', is_sync=True)
        assert duplicate['status'] == 'ALREADY_RECORDED', duplicate
        _pass('dom_work_artifact: commit + test_report linked (duplicate -> ALREADY_RECORDED)')

        # ------------------------------------------------------ 5 outcome ---
        outcome = svc.work_outcome(wu, 'tests_passed', 'pass', evidence_hash='c' * 64, runner='ci')
        assert outcome['status'] == 'OUTCOME_RECORDED', outcome
        assert outcome['kind'] == 'tests_passed' and outcome['verdict'] == 'pass' and outcome['runner'] == 'ci'
        assert outcome['anchor_seq'] >= 1 and len(outcome['anchor_hash']) == 64, outcome
        _pass('dom_work_outcome: tests_passed/pass recorded with the chain anchor')

        # --------------------------------------------------------- 6 close --
        before = svc.work_status()
        assert before['status'] == 'WORK_STATUS' and before['open_count'] == 1, before
        assert before['committed_count'] == 1 and before['unattributed_commits'] == [], before
        closed = svc.work_close(wu, 'full', 'tests pass on the committed change')
        assert closed['status'] == 'WORK_CLOSED', closed
        assert closed['to_status'] == 'accepted' and closed['seq'] == 1 and closed['degree'] == 'full', closed
        assert closed['missing'] == [], closed
        assert closed['from_status'] == 'open', closed
        reclose = svc.work_close(wu, 'full', 'again')
        assert reclose['status'] == 'INVALID_FIELD', reclose
        # The WU row is immutable (no status column, no UPDATE/DELETE).
        con = _con(svc)
        try:
            try:
                con.execute("UPDATE work_units SET intent='fix'")
                raise AssertionError('UPDATE work_units should be refused')
            except sqlite3.IntegrityError as error:
                assert 'IMMUTABLE' in str(error), error
        finally:
            con.close()
        _pass('dom_work_close: accepted transition seq=1; second close refused; WU row immutable')

        # --------------------------------------------------------- 7 trace --
        trace = svc.work_trace(target)
        assert trace['status'] == 'WORK_TRACE', trace
        assert trace['target']['kind'] == 'claim' and trace['target']['id'] == target, trace['target']
        roles = {edge['relation'] for edge in trace['edges'] if edge['kind'] == 'usage'}
        assert {'requirement', 'design_basis', 'constraint'} <= roles, roles
        assert any(edge['kind'] == 'usage' and edge['from'] == 'claim:%s@v3' % third['new_claim_id']
                   and edge['to'] == 'wu:' + wu for edge in trace['edges']), trace['edges']
        assert any(edge['kind'] == 'usage' and edge['from'] == 'claim:%s@v1' % design['claim_id']
                   for edge in trace['edges']), trace['edges']
        assert any(edge['kind'] == 'usage' and edge['from'] == 'claim:%s@v2' % constraint2['new_claim_id']
                   for edge in trace['edges']), trace['edges']
        assert any(edge['kind'] == 'artifact' and edge['to'] == 'commit:' + commit_sha for edge in trace['edges'])
        assert any(edge['kind'] == 'outcome' and edge['to'] == 'tests_passed:pass' for edge in trace['edges'])
        assert any(edge['kind'] == 'transition' and edge['to'] == 'accepted' for edge in trace['edges'])
        by_wu = svc.work_trace(wu)
        assert by_wu['target']['kind'] == 'work_unit' and len(by_wu['work_units']) == 1, by_wu['target']
        status = svc.work_status()
        assert status['open_count'] == 0 and status['open_work_units'] == [], status
        assert status['unattributed_commits'] == [], status
        # The branch-filtered status path binds its predicate before ORDER BY (and refuses
        # an undeclared branch with a typed answer instead of a crash).
        filtered = svc.work_status(branch='main')
        assert filtered['status'] == 'WORK_STATUS' and filtered['branch'] == 'main', filtered
        unknown = svc.work_status(branch='no-such-branch')
        assert unknown['status'] == 'UNKNOWN_BRANCH', unknown
        # The same answers travel through the transport: exact signature, handler,
        # lite-only visibility and the closed public record.
        rpc_status = server_mod.dispatch(svc, 'dom_work_status', {'branch': 'main'})
        assert rpc_status['status'] == 'WORK_STATUS' and rpc_status['branch'] == 'main', rpc_status
        projected = public_dto.project_tool('dom_work_status', rpc_status, scope={'main'}, profile='lite')
        assert projected['status'] == 'WORK_STATUS' and projected['open_count'] == 0, projected
        rpc_trace = server_mod.dispatch(svc, 'dom_work_trace', {'target': target})
        projected_trace = public_dto.project_tool('dom_work_trace', rpc_trace, scope={'main'}, profile='lite')
        assert projected_trace['status'] == 'WORK_TRACE' and any(
            edge['kind'] == 'usage' for edge in projected_trace['edges']), projected_trace

        # The row_digest is a digest of the stored row columns (tamper-evident).
        with svc.store.read() as c:
            row = c.execute('SELECT * FROM work_units WHERE wu_id=?', (wu,)).fetchone()
            stored = {key: row[key] for key in row.keys() if key != 'row_digest'}
            assert digest(stored) == row['row_digest'], 'row_digest mismatch'
            assert verify_chain(c)['status'] == 'CHAIN_OK', verify_chain(c)
        _pass('dom_work_trace: typed edges claim@v3/v1/v2 -> WU -> commit/outcome -> accepted; chain OK')

        print('PASS WU/Usage: schema v%d, %d v6 tables, WU=%s usages=3 artifacts=2 outcomes=1, '
              'trace edges=%d, chain OK' % (version, len(V6_TABLES), wu, len(trace['edges'])))
        return 0
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        for root in roots:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == '__main__':
    raise SystemExit(main())
