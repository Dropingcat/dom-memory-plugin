"""Импортёр реестров writer в DOM БД — L2b.

Использование::

    python scripts/import_claims.py \\
        --target /path/to/target/dom-memory/main \\
        --registry /path/to/claims-ledger-20261106

Idempotent: повторный запуск не дублирует клаймы (проверка по тексту+ветке).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

_HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_HERE))


@dataclass
class ClaimRecord:
    cid: str
    text: str
    kind: str
    claim_type: str
    importance: str
    branch: str
    location: dict | None = None
    evidence: list | None = None
    ref_keys: list | None = None
    flags: list | None = None
    debts: list | None = None
    verification: dict | None = None
    original_sentence: str | None = None


def load_registries(base_dir: str, branch_map: dict[str, str],
                    ch2_ver: str = "v3_fixed") -> list[ClaimRecord]:
    import yaml

    registry_files = {
        "ch2": f"pilot_ch2/ch2_claims_dom_{ch2_ver}.yaml",
        "ch3": "ch3_a/ch3a_claims_dom.yaml",
        "ch3b": "ch3_b/ch3b_claims_dom.yaml",
        "autoref": "autoref_v25/autoref_claims_dom.yaml",
    }
    claims: list[ClaimRecord] = []

    for key, rel_path in registry_files.items():
        full_path = Path(base_dir) / rel_path
        if not full_path.exists():
            print(f"  [WARN] {full_path} не найден")
            continue
        branch = branch_map.get(key, key)
        with open(full_path) as f:
            data = yaml.safe_load(f)

        raw_claims = data.get("claims", [])
        if isinstance(raw_claims, dict):
            raw_claims = list(raw_claims.values())
        for c in raw_claims:
            if isinstance(c, dict) and "id" in c and "text" in c:
                claims.append(ClaimRecord(
                    cid=c["id"], text=c["text"], kind=c.get("kind", "factual"),
                    claim_type=c.get("claim_type", ""),
                    importance=c.get("importance", "medium"), branch=branch,
                    location=c.get("location"), evidence=c.get("evidence", []),
                    ref_keys=c.get("ref_keys", []), flags=c.get("flags", []),
                    debts=c.get("debts", []), verification=c.get("verification"),
                    original_sentence=c.get("original_sentence"),
                ))

        for meta_key in ("uncertainty", "debts", "discarded", "references"):
            for item in data.get(meta_key, []):
                if isinstance(item, dict) and "id" in item and "text" in item:
                    claims.append(ClaimRecord(
                        cid=f"{branch}-{meta_key}-{item['id']}", text=item["text"],
                        kind="metadata", claim_type=meta_key,
                        importance=item.get("importance", "medium"), branch=branch,
                    ))

        for rkey in ("retired_claims_v2", "retired_claims_v3"):
            for item in data.get(rkey, []):
                if isinstance(item, dict) and "id" in item:
                    claims.append(ClaimRecord(
                        cid=f"{branch}-RETIRED-{item['id']}",
                        text=item.get("text", f"[retired] {item.get('reason', '')}"),
                        kind="retired", claim_type="retired", importance="low",
                        branch=branch,
                    ))

    print(f"  Загружено: {len(claims)} записей")
    return claims


def import_into_db(target_dir: str, claims: list[ClaimRecord],
                   role: str = "owner", principal: str = "import-bot"):
    from hermes.engine.admission import Service

    target = Path(target_dir)
    target.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("DOM_RUNTIME_ROOT", str(target.parent))
    os.environ.setdefault("DOM_ROLE", role)
    os.environ.setdefault("DOM_PRINCIPAL", principal)

    svc = Service(str(target), profile="lite", role=role, principal=principal)

    with svc.store.read() as c:
        existing_count = c.execute("SELECT COUNT(*) FROM claims").fetchone()[0]

    existing_hashes: set[tuple[str, str]] = set()
    if existing_count > 0:
        with svc.store.read() as c:
            for row in c.execute("SELECT sha256, origin_branch FROM claims"):
                existing_hashes.add((row[0], row[1]))

    stats = {"imported": 0, "duplicates": 0, "errors": 0, "error_details": []}

    for i, cr in enumerate(claims):
        try:
            text_sha = hashlib.sha256(cr.text.encode()).hexdigest()
            key = (text_sha, cr.branch)
            if key in existing_hashes:
                stats["duplicates"] += 1
                continue

            fields = {"keywords": json.dumps([cr.cid, cr.claim_type, cr.kind, cr.importance])}
            if cr.location:
                fields["location"] = json.dumps(cr.location)

            result = svc.claim(
                branch=cr.branch, type=cr.claim_type or "factual",
                text=cr.text, **fields,
            )
            if isinstance(result, dict) and result.get("status") in (
                "RECORDED_CANDIDATE", "CLAIM_ADMITTED", "ALREADY_RECORDED",
            ):
                stats["imported"] += 1
                existing_hashes.add(key)
            else:
                stats["errors"] += 1
                stats["error_details"].append(f"{cr.cid}: {result}")
        except Exception as e:
            stats["errors"] += 1
            stats["error_details"].append(f"{cr.cid}: {e}")

        if (i + 1) % 200 == 0:
            print(f"  Прогресс: {i+1}/{len(claims)} — "
                  f"imported={stats['imported']}, dupes={stats['duplicates']}")

    return stats


def main():
    parser = argparse.ArgumentParser(description="Импорт реестров writer в DOM")
    parser.add_argument("--target", default=None,
                        help="Целевая DOM директория (по умолч. runtime/WRITER/home)")
    parser.add_argument("--registry",
                        default="E:/opencode_harness_portable/projects/claims-ledger-20261106",
                        help="Путь к claims-ledger")
    parser.add_argument("--ch2", default="v3_fixed", help="Версия ch2")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--branch-mapping",
                        default="ch2=CH-02,ch3=CH-03a,ch3b=CH-03b,autoref=AUTOREF")
    args = parser.parse_args()

    branch_map = {}
    for pair in args.branch_mapping.split(","):
        if "=" in pair:
            k, v = pair.split("=", 1)
            branch_map[k.strip()] = v.strip()

    print("=== L2b: Импорт реестров writer ===")
    print(f"  Реестры: {args.registry}")
    print(f"  Версия ch2: {args.ch2}")
    print(f"  Маппинг: {branch_map}")

    claims = load_registries(args.registry, branch_map, args.ch2)

    if args.dry_run:
        print("  [DRY-RUN] Запись не производилась")
        return

    target = Path(args.target) if args.target else (
        Path(_HERE) / "runtime" / "WRITER" / "home")
    print(f"  Цель: {target}")

    stats = import_into_db(str(target), claims)

    print("\n=== Итоги импорта ===")
    print(f"  Импортировано: {stats['imported']}")
    print(f"  Дубликатов (пропущено): {stats['duplicates']}")
    print(f"  Ошибок: {stats['errors']}")
    if stats["error_details"]:
        print("  Первые 5 ошибок:")
        for e in stats["error_details"][:5]:
            print(f"    {e}")


if __name__ == "__main__":
    main()