"""Skill queue producer — plan brief -> select_step queue block.

The producer is a thin adapter over ``hermes.engine.skill_select.select_step``:
it parses the machine-readable ``CURRENT:`` line of the DOM brief into a
micro-step, adds the Hermes skill roots, and returns the rendered block plus
the ids the tau-gate hashes.  No second pipeline: every decision (index walk,
BM25, multi-marker hint, consensus, deep analysis, render) belongs to
``select_step``.

Two entry points:

* :func:`step_from_brief` — pure parser, no I/O.  Returns a dict suitable for
  ``micro_step`` or ``None`` when the brief carries no step and no CAP.
* :func:`produce` — runs the pipeline and returns ``{step, result, queue,
  block}``.  Advisory: any failure is logged and ``None`` is returned, so a
  broken skill index never blocks a model request.

``build_queue``/``format_queue_block`` stay as the compatibility API used by
older callers; they now delegate to the same pipeline.
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]          # hermes/
CONFIG = ROOT / "config"

_CURRENT_RE = re.compile(r'^\s*CURRENT(?:\s*\(auto\))?:\s*(.+)$', re.IGNORECASE)
_PATH_TITLE_RE = re.compile(r'^(\S+)\s+"(.*?)"')
_PLAN_RE = re.compile(r'(?:\bplan|\bПЛАН)\s+r(\d+)', re.IGNORECASE)
_CAP_RE = re.compile(r'\bCAP:\s*(.*)$', re.IGNORECASE)
_CONTEXT_KEYS = ('CURRENT MEANING', 'WHY', 'NOW', 'VECTOR')
_NOT_RECORDED = {'', '?', 'not recorded', 'не записано'}
# Machine-readable "ДАЛЕЕ ПО ПЛАНУ" rows the brief renders for the following
# plan items (prefetch window, master-plan A3: current + up to 3 following).
_NEXT_SECTION_RE = re.compile(r'^\s*(?:─{1,4}|—{1,3}|–{1,3}|[-_]{1,4})\s*ДАЛЕЕ\s+ПО\s+ПЛАНУ\s*(?:─{1,4}|—{1,3}|–{1,3}|[-_]{1,4})', re.IGNORECASE)
_NEXT_ROW_RE = re.compile(r'^\s*→\s+(\S+)\s+(.+?)\s+\[(.*?)\]\s*$')
_MAX_PREFETCH = 3
_VARIANT_ROW_RE = re.compile(r'^[ \t]*([A-H]):[ \t]+(\S+)[ \t]+(.+?)[ \t]*[-‖―][ \t]+(.+?)[ \t]*$', re.UNICODE)



def _skill_roots() -> list[Path]:
    """Skill roots for Hermes: the ported skills first, then host roots.

    ``DOM_SKILL_ROOTS`` (os.pathsep-separated) overrides the list; tests use it
    to keep the index small and deterministic.
    """
    override = os.environ.get('DOM_SKILL_ROOTS')
    if override:
        candidates = [Path(part).expanduser() for part in override.split(os.pathsep) if part.strip()]
    else:
        home = Path.home()
        candidates = [
            ROOT / 'skills',
            home / '.hermes' / 'skills',
            home / '.claude' / 'skills',
            home / '.config' / 'opencode' / 'skills',
        ]
    seen: set[str] = set()
    roots: list[Path] = []
    for path in candidates:
        key = str(path)
        if key in seen or not path.is_dir():
            continue
        seen.add(key)
        roots.append(path)
    return roots


def _plan_version(text: str) -> int:
    match = _PLAN_RE.search(text or '')
    return int(match.group(1)) if match else 0


def _caps_from_line(line: str) -> list[str]:
    """CAP list of a CURRENT line; stops at the trailing ``→ context`` marker."""
    match = _CAP_RE.search(line)
    if not match:
        return []
    raw = match.group(1).split('→', 1)[0]
    caps: list[str] = []
    for part in raw.split(','):
        part = part.strip()
        if part:
            caps.append(part)
    return caps


def _standalone_caps(text: str) -> list[str]:
    """CAP declarations on their own line (degraded briefs without a CURRENT line)."""
    caps: list[str] = []
    for line in text.splitlines():
        if line.strip().upper().startswith('CAP:'):
            caps.extend(_caps_from_line(line))
    return caps


def _context_from_brief(text: str) -> str:
    values: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        for key in _CONTEXT_KEYS:
            prefix = key + ':'
            if stripped.startswith(prefix):
                value = stripped[len(prefix):].strip()
                if value.casefold() not in _NOT_RECORDED:
                    values.append(value)
                break
    return ' '.join(values)[:600]


def _fallback_next_from_brief(text: str, current_id: str) -> tuple[str, list[dict[str, Any]]]:
    """Rows are absent (a leaf plan with no ДАЛЕЕ rows): leave the prefetch
    window empty only when there is no context at all.  Order: variant rows
    (``A: path -- title``), then ONE context-derived step (promptizer clauses
    CURRENT MEANING/WHY/NOW/VECTOR joined -- the always-present direction when
    the brief carries any context), so the ``next:`` slot stays occupied.
    """
    rows: list[dict[str, Any]] = []
    for line in text.splitlines():
        match = _VARIANT_ROW_RE.match(line)
        if match:
            label, path, title = match.group(1).strip(), match.group(2).strip(), match.group(3).strip()
            if path and title:
                rows.append({'step_id': path,
                             'title': ('variant %s: %s — %s' % (label, match.group(3).strip(), match.group(4).strip()))[:180],
                             'cap': [], 'context': _context_from_brief(text), 'plan_version': _plan_version(text),
                             'status': 'variant'})
            if len(rows) >= _MAX_PREFETCH:
                return rows
    if rows:
        return rows
    # Level 3 — walk UP the tree: the brief's lineage rows (root -> parent)
    # give the ancestry; propose the nearest ancestor whose row is neither
    # done nor cancelled (the user asked: keep rising until the root plan
    # closes).  Current step itself is already the CURRENT row — excluded.
    lineage = _lineage_rows(text, current_id)
    for path, title, _branch, status in reversed(lineage):
        if status in ('done', 'cancelled'):
            continue
        rows.append({'step_id': path, 'title': ' '.join(title.split())[:180],
                     'cap': [], 'context': _context_from_brief(text),
                     'plan_version': _plan_version(text), 'status': status or 'above'})
        if len(rows) >= _MAX_PREFETCH:
            return 'level3_hit', rows
    if lineage:
        return 'level3_all_closed', rows  # every ancestor closed: root plan finished
    if not lineage:
        # level 3 was silently UNAVAILABLE (no lineage rows in the brief) - not
        # the same outcome as 'checked and closed'; log so the empty window is
        # diagnosable instead of a silent [] (E22 F-002).
        import sys
        print('[skill_queue_producer] level3_skipped_no_lineage: brief has no 4-space lineage rows; '
              'falling to level 4 (context-derived) or []', file=sys.stderr)
        status = 'level3_skipped_no_lineage'
    else:
        status = 'level3_all_closed'
    context = _context_from_brief(text)
    if context and current_id:
        direction = ' '.join(context.split())[:180]
        if direction.casefold() not in _NOT_RECORDED:
            rows.append({'step_id': '%s.next' % current_id, 'title': direction,
                         'cap': [], 'context': context, 'plan_version': _plan_version(text),
                         'status': 'derived'})
    return status, rows


def _lineage_rows(text: str, current_id: str) -> list[tuple[str, str, str, str]]:
    """Ancestry parsed from the brief's lineage rows (4-space indent).

    Each tuple: (path, title, branch, status), in document order (root first,
    current last).  The row equal to current_id is skipped (it IS the CURRENT
    step).  Done/cancelled ancestors stay in the list: they drive the
    'root plan closed' decision.
    """
    rows: list[tuple[str, str, str, str]] = []
    for line in text.splitlines():
        match = re.match(r'^[ \t]{4}(\S+)[ \t]+"(.+?)"[ \t]+\[(\S*)\][ \t]+\[(\S*)\]', line)
        if not match:
            continue
        path, title = match.group(1).strip(), match.group(2).strip()
        if path == current_id:
            continue
        rows.append((path, title, match.group(3).strip(), match.group(4).strip()))
    return rows


def next_steps_from_brief(text: str, max_steps: int = _MAX_PREFETCH) -> list[dict[str, Any]]:
    """Machine-readable prefetch window from the brief's ``ДАЛЕЕ ПО ПЛАНУ`` rows.

    Master-plan A3: the queue carries the current step plus up to three
    following ones.  The brief already renders those rows; this parser turns
    them into step dicts (``micro_step`` accepts them) so ``select_step`` can
    prefetch the next-step analyses and the rendered block gains
    ``next:`` / ``then:`` / ``future:`` lines.

    The first row of a section could repeat the current path; it is dropped
    when it equals the CURRENT step id of the same brief.  A brief without a
    section stays an empty window — the caller gets the current step only.
    """
    text = str(text or '')
    if not text.strip():
        return []
    in_section = False
    current_step = step_from_brief(text)
    current_id = current_step['step_id'] if current_step else None
    rows: list[dict[str, Any]] = []
    context = _context_from_brief(text)
    for line in text.splitlines():
        if in_section is False:
            if _NEXT_SECTION_RE.match(line):
                in_section = True
            continue
        row_match = _NEXT_ROW_RE.match(line)
        if not row_match:
            continue
        path, title, status = row_match.group(1).strip(), row_match.group(2).strip(), row_match.group(3).strip()
        if not path or not title:
            continue
        if current_id and path == current_id:
            continue  # the brief may repeat the current row at the section start
        if len(rows) >= max_steps:
            break
        rows.append({
            'step_id': path,
            'title': ' '.join(title.split())[:180],
            'cap': [],
            'context': context,
            'plan_version': _plan_version(text),
            'status': status,
        })
    if not rows:
        level3_status, rows = _fallback_next_from_brief(text, current_id)
        rows = rows[:_MAX_PREFETCH]
        if level3_status == 'level3_skipped_no_lineage':
            import logging
            logging.getLogger('hermes.skill_queue_producer').warning(
                'brief for step %s has no lineage rows: level-3 tree ascent was not evaluated', current_id)
    return rows


def step_from_brief(dom_context: str) -> dict[str, Any] | None:
    """Parse the brief's CURRENT line (or a bare CAP declaration) into a step.

    A brief with neither a CURRENT line nor a CAP declaration is not a step:
    returning ``None`` lets the caller skip the queue instead of inventing one.
    """
    text = str(dom_context or '')
    if not text.strip():
        return None

    current_line = ''
    for line in text.splitlines():
        if _CURRENT_RE.match(line):
            current_line = line
            break

    if current_line:
        body = _CURRENT_RE.match(current_line).group(1).strip()
        match = _PATH_TITLE_RE.match(body)
        if match:
            step_id, title = match.group(1).strip(), match.group(2).strip()
        else:
            step_id, title = body.split(' ', 1)[0].strip(), body.strip()
        if not step_id or not title:
            return None
        caps = _caps_from_line(body) or _standalone_caps(text)
        return {
            'step_id': step_id,
            'title': title[:500],
            'cap': caps,
            'context': _context_from_brief(text),
            'plan_version': _plan_version(text),
        }

    # Degraded brief: no CURRENT line, but a CAP declaration is still a valid
    # capability envelope (the old producer used it; keep that behaviour).
    caps = _standalone_caps(text)
    if not caps:
        return None
    digest = hashlib.sha256(text.encode('utf-8')).hexdigest()[:16]
    return {
        'step_id': 'context:' + digest,
        'title': 'DOM context',
        'cap': caps,
        'context': text[:600],
        'plan_version': _plan_version(text),
    }


def _normalize_plan_version(value: Any) -> int:
    if isinstance(value, int):
        return max(0, value)
    match = re.search(r'(\d+)', str(value or ''))
    return int(match.group(1)) if match else 0


def produce(dom_context: str, plan_revision: Any = '', skills=None,
            queue: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """Run ``select_step`` for the brief's active step.

    ``queue`` is the prefetch window (master-plan A3: current + up to three
    following steps).  When ``None`` the producer parses the brief's
    ``ДАЛЕЕ ПО ПЛАНУ`` rows itself.

    Returns ``{"step": MicroStep, "result": dict, "queue": list[str],
    "block": str, "prefetch": list[str]}`` or ``None`` when there is no step /
    the pipeline failed.
    """
    step = step_from_brief(dom_context)
    if not step:
        return None
    plan_version = _normalize_plan_version(plan_revision) or int(step.get('plan_version') or 0)
    prefetch_steps = list(queue) if queue is not None else next_steps_from_brief(dom_context)
    try:
        from ..engine import skill_select as _select

        step_obj = _select.micro_step(step, plan_version)
        skill_list = list(skills) if skills is not None else _select.collect_skills(_skill_roots())
        result = _select.select_step(
            step_obj,
            queue=prefetch_steps,
            next_steps=prefetch_steps,
            plan_version=step_obj.plan_version,
            skills=skill_list,
        )
    except Exception as exc:  # the hook must never raise into the host
        print('[skill_queue_producer] %s: %s' % (type(exc).__name__, str(exc)[:200]), file=sys.stderr)
        return None
    return {
        'step': step_obj,
        'result': result,
        'queue': list(result.get('queue') or ()),
        'block': str(result.get('block') or ''),
        'prefetch': list(result.get('prefetch') or ()),
    }


def build_queue(dom_context: str, plan_revision: str = '') -> list[dict[str, Any]]:
    """Compatibility API: the selected queue as ``{skill, confidence, reason}``."""
    produced = produce(dom_context, plan_revision)
    if not produced:
        return []
    confidence_bp = int(produced['result'].get('confidence_bp') or 0)
    return [
        {
            'skill': skill_id,
            'confidence': round(confidence_bp / 10000.0, 4) if confidence_bp else 0.5,
            'reason': 'select_step',
        }
        for skill_id in produced['queue']
    ]


def format_queue_block(queue: list[dict[str, Any]]) -> str:
    """Format a queue as a compact injection block (compatibility API)."""
    if not queue:
        return ''
    lines = ['[Skill Queue]']
    for item in queue:
        conf = f"{float(item.get('confidence') or 0):.0%}"
        lines.append(f"  → {item['skill']} (confidence: {conf}) — {item.get('reason', '')}")
    return '\n'.join(lines)


__all__ = [
    'build_queue',
    'format_queue_block',
    'produce',
    'step_from_brief',
]
