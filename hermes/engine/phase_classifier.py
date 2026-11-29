"""Deterministic phase classifier for a micro-step (sigma) title.

Six values: ``inspect``, ``modify``, ``verify``, ``document``, ``decide`` and the
``unknown`` fallback.  Classification looks at the first verb in the title: the
closed RU/EN dictionary lives in ``phase.json`` (v1) and is loaded once, with no
DB, no I/O beyond that file and no model.

Matching is deliberately shallow and reproducible:

1. exact verb match on the first content word,
2. shared-prefix match (at least four characters) to absorb inflection
   (``миграционная`` -> ``мигрировать``),
3. otherwise the fallback.

Ambiguity is resolved conservatively: when two different phases share the
longest prefix, the token does not vote and the scan moves on.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PHASE_JSON = Path(__file__).with_name('phase.json')

PUNCTUATION = '.,;:!?()[]{}\'"«»—–-…'
MAX_SCAN_WORDS = 3      # titles may start with "1." / "AQ600.1"; inspect the first words
MIN_PREFIX = 4          # 'про' is too short; 'мигр' is a usable stem
_ALPHA = re.compile(r'[^\W\d_]', re.UNICODE)


def _words(title) -> list[str]:
    """Content words of a title, lower-cased and stripped of edge punctuation."""
    words = []
    for raw in str(title or '').split():
        word = raw.strip(PUNCTUATION).lower()
        if word and _ALPHA.search(word):
            words.append(word)
    return words


class PhaseClassifier:
    """Map a sigma title to one of five phases, or ``unknown``.

    ``data`` accepts a parsed ``phase.json`` payload (used by tests to pin a
    fixture); by default the bundled dictionary is read from disk once.
    """

    def __init__(self, data=None):
        self._data = data if data is not None else json.loads(PHASE_JSON.read_text(encoding='utf-8'))
        self._index: dict[str, str] = {}
        self._build_index()

    def _build_index(self) -> None:
        for phase, spec in self._data['values'].items():
            for verbs in spec.values():
                for verb in verbs:
                    self._index[str(verb).strip().lower()] = phase

    def classify(self, title) -> str:
        """First verb in the title -> phase, else the configured fallback."""
        if not title:
            return self.fallback
        for word in _words(title)[:MAX_SCAN_WORDS]:
            phase = self._index.get(word)
            if phase:
                return phase
            phase = self._prefix_phase(word)
            if phase:
                return phase
        return self.fallback

    def _prefix_phase(self, word: str) -> str:
        """Phase for the longest shared prefix >= MIN_PREFIX, '' when ambiguous/too short."""
        best_len = 0
        best_phases: set[str] = set()
        for verb, phase in self._index.items():
            limit = min(len(word), len(verb))
            common = 0
            while common < limit and word[common] == verb[common]:
                common += 1
            if common < MIN_PREFIX:
                continue
            if common > best_len:
                best_len, best_phases = common, {phase}
            elif common == best_len:
                best_phases.add(phase)
        return next(iter(best_phases)) if len(best_phases) == 1 else ''

    @property
    def fallback(self) -> str:
        return str(self._data.get('fallback') or 'unknown')

    @property
    def version(self) -> int:
        return int(self._data.get('version', 1))

    @property
    def phases(self) -> tuple[str, ...]:
        return tuple(self._data['values'].keys())
