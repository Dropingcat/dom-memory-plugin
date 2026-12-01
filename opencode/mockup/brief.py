"""Deterministic project brief for prompt injection.

The brief is a pointer, not a claim dump: root request, the active plan lineage
(root -> branch -> sub-branch -> current block), each level's baseline from the
header claim's `context` property, done/planned, risks, anchors, execution
vector and a short checklist.  It never invents a relationship.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from . import planning, promptizer
from .admission import verify_chain

MAX_CHARS = 3400
RISK_WORDS = ('risk', 'blocker', 'аналит', 'analysis', 'decision', 'риск', 'блокер')


def _short(value, limit=260):
    text = ' '.join(str(value or '').split())
    return text if len(text) <= limit else text[:limit - 1] + '…'


def _last_claim_ref(c):
    """Return the most recent claim_id (short form) for the brief header, or '?'."""
    try:
        row = c.execute("SELECT id FROM claims ORDER BY rowid DESC LIMIT 1").fetchone()
        if row:
            return row[0][:8]
    except Exception:
        pass
    return '?'


def _header(c, task):
    claim_id = planning._header_claim(c, task['plan_task_id'])
    if not claim_id:
        return None, {}
    return claim_id, planning._properties(c, claim_id)


def _line(task, header, props):
    baseline = props.get('context') or props.get('user_context') or task.get('title') or ''
    return '%s "%s" [%s %s] baseline: %s (claim %s)' % (
        task.get('path'), _short(task.get('title'), 90), task.get('branch') or '?', task.get('status') or '?',
        _short(baseline, 300), (header or '?')[:8],
    )


def _capabilities(props):
    """Capabilities declared by the header's ``accept`` property, never guessed.

    ``dom_annotate`` stores a property value as text, so a JSON-encoded list is
    decoded first; an absent, malformed or unmapped ``accept`` yields no CAP
    line, so the producer receives ``cap: []`` instead of an invented envelope.
    """
    accept = props.get('accept')
    if accept is None:
        return []  # no declaration: `gaps: not-declared` is the honest answer
    if isinstance(accept, str) and not accept.strip():
        return []  # cleared by a newer plan revision that declares nothing
    if isinstance(accept, str):
        try:
            accept = json.loads(accept)
        except ValueError:
            print('[dom-memory] brief CAP empty: accept property is not valid JSON', file=sys.stderr)
            return []
    if isinstance(accept, dict):
        accept = [accept]
    if not isinstance(accept, list):
        print('[dom-memory] brief CAP empty: accept property is not a list', file=sys.stderr)
        return []
    if not accept:
        return []  # explicitly empty: a newer plan withdrew the acceptance criteria
    try:
        from .skill_router import capabilities_from_accept
        caps, _unmapped = capabilities_from_accept(accept)
    except (ImportError, TypeError, ValueError) as e:
        print('[dom-memory] brief CAP empty: %s' % type(e).__name__, file=sys.stderr)
        return []
    if not caps:
        print('[dom-memory] brief CAP empty: accept declared but no capability mapping', file=sys.stderr)
    return list(caps)


def _source(resolved, default='not recorded'):
    if not resolved.get('text'):
        return default
    return '%s %s' % (resolved.get('source'), (resolved.get('anchor') or '?')[:8])


def _choose_current(rows, children):
    in_progress = [row for row in rows if row.get('status') == 'in_progress']
    if in_progress:
        return in_progress[0]
    pending = [row for row in rows if row.get('status') not in ('done', 'cancelled')]
    for row in pending:
        kids = children.get(row['plan_task_id'], [])
        if not any(kid.get('status') not in ('done', 'cancelled') for kid in kids):
            return row
    return pending[0] if pending else None


def project_brief(svc, max_chars=MAX_CHARS):
    """Return the compact prompt brief for the agent: current task, next steps, git context.

    Design: the agent reads this in ~2 seconds.  Every line answers one of:
    WHERE AM I / WHAT DO I DO / WHAT'S NEXT / WHERE IS THE CODE.
    No hex ids, no internal metrics, no generic checklist.
    """
    with svc.store.read() as c:
        svc.integrity_gate(c)
        state = c.execute(
            'SELECT source_revision FROM plan_projection_state WHERE source=? ORDER BY rowid DESC LIMIT 1',
            ('agent',),
        ).fetchone()
        revision = state[0] if state else None
        rows = [dict(row) for row in c.execute(
            'SELECT v.*, b.branch, b.level FROM current_plan_tasks v '
            'LEFT JOIN plan_branches b ON b.plan_task_id=v.plan_task_id '
            'WHERE v.archived=0 ORDER BY v.path'
        )]
        total_claims = c.execute('SELECT count(*) FROM claims').fetchone()[0]
        integrity = verify_chain(c)['status']
        children = {}
        by_id = {}
        for row in rows:
            by_id[row['plan_task_id']] = row
            children.setdefault(row['parent_id'], []).append(row)
        current = _choose_current(rows, children)
        if current is None:
            return '[DOM MEMORY INDEX] no active plan items; call dom_plan_status/dom_plan_ingest.\n'

        # line from root through parents to current
        lineage = []
        cursor = current
        while cursor is not None:
            lineage.append(cursor)
            cursor = by_id.get(cursor.get('parent_id'))
        lineage.reverse()

        # root claim: main_task, meaning, gits, explicit current_task pin
        root_row = c.execute('SELECT request_claim_id FROM project_root WHERE id=1').fetchone()
        root_id = root_row[0] if root_row else None
        root_text = planning._claim_text(c, root_id) if root_id else None
        root_props = planning._properties(c, root_id) if root_id else {}
        main_task = root_props.get('main_task') or root_text or 'not recorded'
        main_meaning = root_props.get('main_task_meaning') or 'not recorded'
        explicit = root_props.get('current_task')
        explicit_active = False
        if explicit:
            found = planning.resolve_task(c, explicit)
            if found is not None:
                found = dict(found)
            if found and not found.get('archived') and found.get('plan_task_id') in by_id:
                candidate = by_id[found['plan_task_id']]
                if candidate.get('status') not in ('done', 'cancelled'):
                    current = candidate
                    explicit_active = True
                    lineage = []
                    cursor = current
                    while cursor is not None:
                        lineage.append(cursor)
                        cursor = by_id.get(cursor.get('parent_id'))
                    lineage.reverse()

                # ======================== BUILD LINES ========================
        # 4 sections: WHERE (plan) -> WHAT NOW (task + CURRENT + how) ->
        # FIRST NEXT (handoff).  Everything else is on demand via MCP
        # (dom_plan_tree / dom_skill_queue / dom_find), not every prompt.
        lines = []
        SEP = '  ── '

        # ── 1. ПЛАН: revision + goal — why am I here ──
        summary_compact = 'ПЛАН %s · %d задач' % (revision or '?', len(rows))
        lines.append('── ПАМЯТЬ ПРОЕКТА ──────────────────────────────────')
        lines.append('  ' + summary_compact)
        if main_task and main_task != 'not recorded':
            goal = _short(main_task + (' — ' + main_meaning if main_meaning != 'not recorded' else ''), 240)
            lines.append('  ЦЕЛЬ: ' + goal)

        # ── 2. ТЕКУЩАЯ ЗАДАЧА: lineage + how (context) ──
        lines.append('')
        lines.append(SEP + 'ТЕКУЩАЯ ЗАДАЧА ' + SEP)
        indent_curr = '  '
        for task in lineage:
            h, p = _header(c, task)
            title_show = _short(task.get('title'), 90)
            baseline = p.get('context') or ''
            base_parts = [task.get('path'), title_show]
            if task.get('branch'):
                base_parts.append('[' + task['branch'] + ']')
            if task.get('status'):
                base_parts.append('[' + task['status'] + ']')
            lines.append(indent_curr + ' '.join(base_parts))
            if baseline:
                lines.append(indent_curr + '  → ' + _short(baseline, 200))

        # ── 3. CURRENT: one readable line. No anchor, no CAP — the skill router
        #        reads them from props directly; the agent does not need hex ids.
        curr_path = current.get('path', '?')
        curr_title = _short(current.get('title', ''), 90)
        curr_branch = current.get('branch') or ''
        curr_status = current.get('status') or ''
        curr_header, curr_props = _header(c, current)
        curr_context = curr_props.get('context') or ''
        caps = _capabilities(curr_props)  # for the skill router, NOT rendered
        curr_parts = [curr_path]
        if curr_title:
            curr_parts.append('"%s"' % curr_title)
        if curr_branch:
            curr_parts.append('[%s]' % curr_branch)
        if curr_status:
            curr_parts.append('[%s]' % curr_status)
        lines.append('  CURRENT: ' + ' '.join(curr_parts))

        # how: plan-item context is the "how/why" of this step
        if curr_context:
            lines.append('    → ' + _short(curr_context, 240))
        else:
            def _promptizer_safe(c, name, props, task_id, context, anchor):
                try:
                    return promptizer.resolve(c, name, props, task_id, context, anchor)
                except Exception:
                    return {'text': '', 'source': 'error', 'anchor': ''}
            step_meaning = _promptizer_safe(c, 'current_meaning', curr_props, current['plan_task_id'], curr_context, curr_header or '')
            if step_meaning['text']:
                lines.append('    WHAT: ' + _short(step_meaning['text'], 240))

        # loop closer: the step result goes into DOM as a claim
        lines.append('  → Итог шага запиши в DOM: execute tools["dom-memory"].dom_claim({plan_task: "%s", '
                     'type: "text", text: "Сейчас: <итог шага>", keywords: ["now"]})' % curr_path)
        lines.append('    (dom_plan_ingest — только для плана, не для итогов шага)')

        # ── 4. ДАЛЕЕ: ПЕРВЫМ ДЕЛОМ — the handoff (next task + how) ──
        planned = [row for row in children.get(current['plan_task_id'], []) if row.get('status') not in ('done', 'cancelled')]
        siblings = children.get(current.get('parent_id'), [])
        planned += [row for row in siblings if row is not current and row.get('status') not in ('done', 'cancelled')]
        if planned:
            nxt = planned[0]
            h_n, p_n = _header(c, nxt)
            ctx_n = p_n.get('context') or ''
            lines.append('')
            lines.append(SEP + 'ДАЛЕЕ: ПЕРВЫМ ДЕЛОМ ' + SEP)
            lines.append('    → ' + nxt.get('path') + ' "' + _short(nxt.get('title'), 80) + '"')
            if ctx_n:
                lines.append('    Как: ' + _short(ctx_n, 180))

    text = '\n'.join(lines)
    return text if len(text) <= max_chars else text[:max_chars - 1] + '…'
# hook trigger 2026-12-01T07:34:29.5998178+03:00
