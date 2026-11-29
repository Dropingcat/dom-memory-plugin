#!/usr/bin/env python3
"""scripts/cnu_validator.py — Цикл Нативного Улучшения: 5-уровневый фильтр.

Применяется к любому новому коду, промпту или архитектурному решению.
Если L4 или L5 — "ну, чтобы просто было" — решение overkill.

Формат:
    python scripts/cnu_validator.py --name "grain_extractor" --l1 "..."
    python scripts/cnu_validator.py --name "predictive_planner" --l1 "..." --l2 "..."
    python scripts/cnu_validator.py --list  # показать все валидации
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

Verdict = Literal["ADOPT", "DEFER", "SIMPLIFY", "REJECT"]


@dataclass
class CNUEntry:
    name: str
    l1_artifact: str
    l2_mechanism: str
    l3_process: str
    l4_risk: str
    l5_strategy: str
    verdict: Verdict = "DEFER"

    def evaluate(self) -> Verdict:
        """Автоматическая оценка на основе качества ответов."""
        # Каждый уровень оценивается: 0=нет ответа, 1=размыто, 2=конкретно
        scores = []
        for level, text in [
            (1, self.l1_artifact), (2, self.l2_mechanism),
            (3, self.l3_process), (4, self.l4_risk), (5, self.l5_strategy),
        ]:
            if not text:
                scores.append(0)
            elif len(text) < 30:
                scores.append(1)
            else:
                scores.append(2)

        avg = sum(scores) / len(scores)

        if scores[3] <= 1:  # L4 слабый
            self.verdict = "REJECT" if avg < 1 else "SIMPLIFY"
        elif scores[4] <= 1:  # L5 слабый
            self.verdict = "DEFER"
        else:
            self.verdict = "ADOPT"

        return self.verdict


class CNURegistry:
    """Реестр всех ЦНУ-валидаций."""

    def __init__(self, path: Path | None = None):
        self.path = path or Path("docs/metrics/cnu-registry.json")
        self._entries: list[CNUEntry] = []
        self._load()

    def _load(self):
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for item in data.get("entries", []):
                self._entries.append(CNUEntry(**item))

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "schema": "cnu-registry/1",
            "entries": [
                {"name": e.name, "l1_artifact": e.l1_artifact,
                 "l2_mechanism": e.l2_mechanism, "l3_process": e.l3_process,
                 "l4_risk": e.l4_risk, "l5_strategy": e.l5_strategy,
                 "verdict": e.verdict}
                for e in self._entries
            ]
        }
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2))

    def register(self, entry: CNUEntry) -> Verdict:
        v = entry.evaluate()
        self._entries.append(entry)
        self._save()
        return v

    def list(self) -> list[CNUEntry]:
        return list(self._entries)


# ============================================================================
# KNOWN EVALUATIONS
# ============================================================================
KNOWN = {
    "grain_extractor": CNUEntry(
        name="grain_extractor",
        l1_artifact="grain_extractor.py - izvlekaet zerna iz AI-sessiy, pishet v watcher.log cherez checkpoint_hook",
        l2_mechanism="formalizacia nestrukturirovannogo texta v objecty grain s tipom, svyazami, metrikami cherez RE->LLM->dedup pipeline",
        l3_process="детерминированный pipeline: RE fast filter → LLM classifier → dedup → metrics. Одинаковый вход → одинаковый выход",
        l4_risk="предотвращает потерю информации из сессии (ранее 80% первых зёрен отбрасывались no_context правилом без следа)",
        l5_strategy="каждое зерно → action (inject в промпт) → улучшение следующей итерации. Система становится умнее с каждым циклом",
    ),
    "predictive_planner": CNUEntry(
        name="predictive_planner",
        l1_artifact="predictive_planner.py - predskazyvaet 1-3 sleduyushih shaga agenta cherez analiz harnessa deystviy",
        l2_mechanism="ActionInterpreter -> DispositionComparator -> NextStepPredictor -> PathConstructor. Sravnenie deystviy s dispoziciey",
        l3_process="determinirovanniy konveyer s 4 komponentami, kazhdy s odnoy otvetstvennostyu",
        l4_risk="predotvraschaet dreyf konteksta: agent mozhet uverenno idti ne tuda, dumaya chto vsyo horosho",
        l5_strategy="pozvolyaet pereyti ot modeli 'chelovek pravit agenta' k modeli 'agent samokorrektiruetsya'",
    ),
    "checkpoint_manager": CNUEntry(
        name="checkpoint_manager + checkpoint_hook",
        l1_artifact="checkpoint_manager.py + checkpoint_hook.py - zapis purpose=checkpoint klaymov v DOM ledger cherez svc.system()",
        l2_mechanism="sozdanie klaymov s purpose=checkpoint posle kazhdogo plan_ingest, sbor metrik v watcher.log, closed loop learning",
        l3_process="I1 obyazatelnost, I2 svyaznost cherez refines, I3 fail-open. 40 testov, 0 failed",
        l4_risk="predotvraschaet tihie blokery - oshibki kotorye ne zamechayutsya, no nakaplyvayutsya. Bez checkpoint ni odin QUEUED ne ostavlyal sleda",
        l5_strategy="kazhdy shag sessii fiksiruetsya v ledger -> collector -> learn -> uluchshenie. Bez etogo rost proekta privodit k potere upravlyaemosti",
    ),
}


def main(argv: list[str] | None = None) -> int:
    import argparse
    p = argparse.ArgumentParser(description="ЦНУ валидатор")
    p.add_argument("--name", help="Имя решения для валидации")
    p.add_argument("--l1", help="L1: Что получим? (артефакт)")
    p.add_argument("--l2", help="L2: Цель? (механика цикла)")
    p.add_argument("--l3", help="L3: Ради чего? (повторяемость)")
    p.add_argument("--l4", help="L4: Чтобы что? (защита от деградации)")
    p.add_argument("--l5", help="L5: Для чего глобально? (рост качества)")
    p.add_argument("--list", action="store_true", help="Показать все валидации")
    p.add_argument("--known", help="Показать известную валидацию", nargs="*")
    args = p.parse_args(argv)

    registry = CNURegistry()

    if args.list:
        for e in registry.list():
            print(f"{e.verdict:8} {e.name}")
            print(f"  L1: {e.l1_artifact[:60]}...")
            print(f"  L5: {e.l5_strategy[:60]}...")
        return 0

    if args.known is not None:
        if not args.known:
            for name in KNOWN:
                entry = KNOWN[name]
                v = entry.evaluate()
                print(f"{'='*60}")
                print(f"{v:8} {entry.name}")
                print(f"{'='*60}")
                print(f"  L1 (Что получим): {entry.l1_artifact}")
                print(f"  L2 (Цель):        {entry.l2_mechanism}")
                print(f"  L3 (Ради чего):   {entry.l3_process}")
                print(f"  L4 (Чтобы что):   {entry.l4_risk}")
                print(f"  L5 (Для чего):    {entry.l5_strategy}")
        else:
            for name in args.known:
                if name in KNOWN:
                    entry = KNOWN[name]
                    v = entry.evaluate()
                    print(f"{v:8} {entry.name}")
                    print(f"  L1: {entry.l1_artifact}")
                    print(f"  L5: {entry.l5_strategy}")
        return 0

    if args.name:
        entry = CNUEntry(
            name=args.name,
            l1_artifact=args.l1 or "",
            l2_mechanism=args.l2 or "",
            l3_process=args.l3 or "",
            l4_risk=args.l4 or "",
            l5_strategy=args.l5 or "",
        )
        v = registry.register(entry)
        print(f"{v:8} {entry.name}")
        print(f"  L1: {entry.l1_artifact[:80]}")
        print(f"  L5: {entry.l5_strategy[:80]}")
        return 0

    p.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())