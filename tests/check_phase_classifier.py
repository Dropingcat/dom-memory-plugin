"""Check the deterministic phase classifier (AQ600).

Six values: inspect, modify, verify, document, decide + ``unknown`` fallback.
Classification comes from the first verb of the sigma title via ``phase.json`` v1.

Run: python -B tests/check_phase_classifier.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The same check runs from the repo root (opencode/ package) and from the
# claude/ mirror (mockup/ at its root).
PACKAGE_DIR = ROOT / "opencode"
if not (PACKAGE_DIR / "mockup").is_dir():
    PACKAGE_DIR = ROOT
sys.path.insert(0, str(PACKAGE_DIR))

from mockup.phase_classifier import PhaseClassifier  # noqa: E402

pc = PhaseClassifier()


def main() -> int:
    # Exact verb match (RU)
    assert 'inspect' == pc.classify('Прочитать текущую схему таблицы claims'), pc.classify('Прочитать ...')
    assert 'modify' == pc.classify('Добавить колонку in_force')
    assert 'modify' == pc.classify('Написать миграцию v4→v5')
    assert 'verify' == pc.classify('Прогнать smoke_cold_start')
    assert 'unknown' == pc.classify(''), 'empty title must be unknown'

    # English verbs
    assert 'modify' == pc.classify('Add column in_force')
    assert 'inspect' == pc.classify('Review the current schema')

    # Prefix match (миграционная → мигрировать → modify)
    assert 'modify' == pc.classify('Миграционная схема v4→v5')

    # Remaining phases and the fallback
    assert 'document' == pc.classify('Описать изменения в GET_STARTED')
    assert 'decide' == pc.classify('Согласовать формат audit-таблиц')
    assert 'verify' == pc.classify('Validate the ledger chain')
    assert 'unknown' == pc.classify('4. CLAIMы'), 'plan numbering must not guess a phase'
    assert 'unknown' == pc.classify('Схема без глагола')

    # Numbered step titles still reach the verb
    assert 'inspect' == pc.classify('AQ600.1 Прочитать phase.json')

    # Phase list: five real phases, unknown is a fallback, not a phase
    assert 'inspect' in pc.phases
    assert 'unknown' not in pc.phases  # unknown is not a phase, it's a fallback
    assert set(pc.phases) == {'inspect', 'modify', 'verify', 'document', 'decide'}, pc.phases
    assert pc.version == 1, pc.version

    # Determinism: same input -> same output, independent of instance
    fresh = PhaseClassifier()
    for title in ('Прочитать схему', 'Add column', 'Миграционная схема', 'Схема'):
        assert pc.classify(title) == fresh.classify(title) == pc.classify(title)

    print("PASS phase_classifier: 6 values, RU/EN, exact + prefix, fallback unknown")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
