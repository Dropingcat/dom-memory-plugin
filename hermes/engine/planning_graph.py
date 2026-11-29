"""Virtual dependency graph computed from DOM links.

Builds reverse index on the fly — no separate graph storage.
Pure functions, testable without a live ledger.
"""
from __future__ import annotations
from collections import defaultdict, deque
from typing import Dict, List, Optional, Tuple


EDGE_KINDS = ("basis", "refines", "supersedes", "variant_of", "measures", "blocks")


def build_reverse_index(edges) -> Dict[str, List[str]]:
    """edges: iterable of {'src','dst','kind'}.
    Returns dst -> [src] (who depends on dst).
    Drop edges with unknown kind or missing src/dst.
    """
    rev: Dict[str, List[str]] = defaultdict(list)
    for e in edges:
        if not isinstance(e, dict):
            continue
        kind = e.get("kind")
        src = e.get("src")
        dst = e.get("dst")
        if kind in EDGE_KINDS and src and dst:
            rev[dst].append(src)
    return dict(rev)


def find_cycles(rev: Dict[str, List[str]]) -> List[Tuple[str, str]]:
    """Detect cycles in reverse index. Returns (src, dst) pairs that form cycles."""
    visited: set = set()
    rec_stack: set = set()
    cycles: List[Tuple[str, str]] = []

    def dfs(node: str):
        visited.add(node)
        rec_stack.add(node)
        for dep in rev.get(node, []):
            if dep not in visited:
                dfs(dep)
            elif dep in rec_stack:
                cycles.append((node, dep))
        rec_stack.discard(node)

    for node in list(rev):
        if node not in visited:
            dfs(node)
    return cycles


def impact_set(rev: Dict[str, List[str]], changed_ids: List[str], max_depth: int = 6) -> List[str]:
    """Transitive closure of dependents. Depth-limited (cycle protection).
    Returns ordered list of affected node ids (not including changed_ids themselves).
    """
    seen: set = set(changed_ids)
    out: List[str] = []
    q: deque = deque((n, 0) for n in changed_ids)
    while q:
        node, d = q.popleft()
        if d >= max_depth:
            continue
        for dep in rev.get(node, []):
            if dep in seen:
                continue
            seen.add(dep)
            out.append(dep)
            q.append((dep, d + 1))
    return out