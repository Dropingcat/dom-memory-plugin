#!/usr/bin/env python3
"""scripts/dom_claims_cache.py — кэш claims из DOM для overlap_score.

Проблема: bridge_mapper.py не может вызвать MCP tools напрямую из Python.
Решение: plan_check_hook (который имеет доступ к DOM) периодически сохраняет
claims в JSON-файл, который bridge_mapper.py читает.

Вызов: python scripts/dom_claims_cache.py --collect [--output cache/claims.json]

Поток:
  1. plan_check_hook вызывает dom_claims_cache.collect(svc)
  2. Функция читает claims из DOM SQLite
  3. Сохраняет в JSON-файл (preview + keywords)
  4. bridge_mapper.compute_overlap_from_dom(subject, cache_data) считает overlap

Инварианты:
  I1 — fail-open: нет файла = overlap=0.0
  I2 — append-only: старый кэш не удаляется при ошибке записи
  I3 — stdlib-only
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_CACHE_PATH = Path(__file__).resolve().parents[1] / ".dom-memory" / "claims_cache.json"


@dataclass
class CachedClaim:
    claim_id: str
    preview: str
    keywords: list[str] = field(default_factory=list)


def collect_from_sqlite(db_path: Path, limit: int = 500) -> list[CachedClaim]:
    """Читает claims из SQLite базы DOM."""
    import sqlite3
    claims: list[CachedClaim] = []
    if not db_path.exists():
        print(f"[dom_claims_cache] SQLite not found: {db_path}", file=sys.stderr)
        return claims
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT c.claim_id, c.body_b64, c.item_ext, "
            "COALESCE(a.keywords, '[]') as keywords "
            "FROM claims c "
            "LEFT JOIN claim_anatomy a ON a.claim_id=c.claim_id "
            "WHERE c.archived=0 "
            "ORDER BY c.created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        for row in rows:
            try:
                body_b64 = row["body_b64"]
                preview = ""
                if body_b64:
                    import base64
                    body = json.loads(base64.b64decode(body_b64).decode("utf-8", errors="replace"))
                    preview = body.get("text", body.get("definition", str(body)[:200]))[:200]
                kw_raw = row["keywords"]
                keywords = json.loads(kw_raw) if isinstance(kw_raw, str) else []
            except Exception:
                preview = row["item_ext"][:200] if row["item_ext"] else ""
                keywords = []
            claims.append(CachedClaim(
                claim_id=row["claim_id"],
                preview=preview or "",
                keywords=keywords if isinstance(keywords, list) else [],
            ))
        conn.close()
    except Exception as e:
        print(f"[dom_claims_cache] SQLite error: {e}", file=sys.stderr)
    return claims


def save_cache(claims: list[CachedClaim], output_path: Path = DEFAULT_CACHE_PATH) -> bool:
    """Сохраняет кэш в JSON-файл."""
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "version": "1.0",
            "total": len(claims),
            "claims": [
                {"claim_id": c.claim_id, "preview": c.preview, "keywords": c.keywords}
                for c in claims
            ],
        }
        output_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        print(f"[dom_claims_cache] saved {len(claims)} claims to {output_path}", file=sys.stderr)
        return True
    except Exception as e:
        print(f"[dom_claims_cache] save error: {e}", file=sys.stderr)
        return False


def load_cache(cache_path: Path = DEFAULT_CACHE_PATH) -> list[CachedClaim]:
    """Загружает claims из кэша."""
    if not cache_path.exists():
        return []
    try:
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        return [
            CachedClaim(claim_id=c["claim_id"], preview=c.get("preview", ""), keywords=c.get("keywords", []))
            for c in data.get("claims", [])
        ]
    except Exception as e:
        print(f"[dom_claims_cache] load error: {e}", file=sys.stderr)
        return []


# =========================================================================
# bridge_mapper integration
# =========================================================================

def get_overlap_claims(cache_path: Path = DEFAULT_CACHE_PATH) -> list[dict]:
    """Возвращает список dict-ов {preview} для bridge_mapper.compute_overlap_from_dom."""
    cached = load_cache(cache_path)
    return [{"preview": c.preview} for c in cached]


# =========================================================================
# CLI
# =========================================================================

def main(argv: list[str] | None = None) -> int:
    """CLI: collect claims from SQLite and save to cache."""
    import argparse
    ap = argparse.ArgumentParser(description="DOM claims cache for E-Anchor overlap_score")
    ap.add_argument("--db-path", default=None, help="SQLite database path")
    ap.add_argument("--output", default=None, help="Output cache path")
    ap.add_argument("--limit", type=int, default=500, help="Max claims")
    args = ap.parse_args(argv)

    if args.db_path:
        db = Path(args.db_path)
    else:
        # Default: search for dom.sqlite3 in standard locations
        candidates = [
            Path("C:/Users/Arhys/.local/share/opencode/worktree/5718a1/cosmic-eagle/.dom-memory/dom.sqlite3"),
            Path("E:/opencode_harness_portable/projects/omh-baseline-dom-mcp/.dom-memory/dom.sqlite3"),
        ]
        db = next((p for p in candidates if p.exists()), Path("dom.sqlite3"))

    claims = collect_from_sqlite(db, args.limit)
    out = Path(args.output) if args.output else DEFAULT_CACHE_PATH
    save_cache(claims, out)
    print(f"[dom_claims_cache] {len(claims)} claims cached -> {out}", file=sys.stderr)
    return 0 if claims else 1


if __name__ == "__main__":
    sys.exit(main())