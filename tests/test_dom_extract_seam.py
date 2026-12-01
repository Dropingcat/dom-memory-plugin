"""Seam №1: S1 → dom_extract. dom_extract_segment — детерминированная сегментация + reason_code (C1–C5).

0 LLM: правило границы CQF §2.4 шаг [1] (структура/маркеры/роли), LLM при неоднозначных границах — не в срезе.
Неоднозначная граница (нет маркера, одна клаузула) → defer BOUNDARY_AMBIGUOUS + information_request (§1: не молчание).
0 хранилищ: чистая функция над UnitRef (проводка в dom_extract — property на существующем dom_claim, I1).

RED → GREEN → REFACTOR (RED = модуль/функция отсутствовали — collector ImportError до реализации был наблюдаем).
"""
import glob
import inspect
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _d(path):
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), path)


YAR_1047 = "Теория в целом поддерживает направление CDE, но с существенной оговоркой"
SCOPE = {"grandline": "GL-1", "line": "L-MEM", "pipeline": "P-DIST"}


def _store_delta() -> int:
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    return before  # дельта считается вызывающим


def test_seam_segment_splits_on_boundary_marker():
    """RED→GREEN: «, но» → 2 единицы, per-unit reason_codes (P1: какое основание, не «извлечено/нет»)."""
    from dom_memory import dom_extract_segment
    out = dom_extract_segment(YAR_1047, SCOPE)
    assert out["decision"] == "accept"
    assert len(out["segments"]) >= 2, "маркер «, но» → 2+ единицы (C1, §2.4[1])"
    seg0 = out["segments"][0]
    assert "unit_ref" in seg0 and seg0["unit_ref"].startswith("unit://GL-1/L-MEM/P-DIST")
    for rc in ("c1", "c2", "c3", "c4", "c5"):
        assert rc in seg0["reason_codes"]  # C1–C5 reason_code, не бинарный вердикт (P1/P5)


def test_seam_boundary_ambiguous_defers_with_reason_not_silence():
    """RED→GREEN: без маркера, одна клаузула → defer BOUNDARY_AMBIGUOUS + information_request.
    §1: молчание — нарушение; LLM-не-сегментация — не в срезе."""
    from dom_memory import dom_extract_segment
    out = dom_extract_segment("Теория поддерживает направление CDE", SCOPE)
    assert out["decision"] == "defer"
    assert out["reason_code"] == "BOUNDARY_AMBIGUOUS"  # не «не подошло» (P2)
    assert out["information_request"]["type"] == "scope_stability"
    assert out["review_trigger"]["event"] == "evidence_threshold_reached"


def test_seam_empty_defer_not_silence():
    """RED→GREEN: пустой текст → defer EMPTY_CONTENT (S4-extract не молчит), не «ошибка». """
    from dom_memory import dom_extract_segment
    out = dom_extract_segment("", SCOPE)
    assert out["decision"] == "defer" and out["reason_code"] == "EMPTY_CONTENT"
    assert out["information_request"]["type"] == "repeated_observation"


def test_seam_exact_hash_duplicate_rejected_as_claim():
    """RED→GREEN: дубликат по exact hash → REJECT_DUPLICATE, адрес остаётся как повторяемость (CQF §2.4[3])."""
    from dom_memory import dom_extract_segment, UnitRef
    u = UnitRef.from_text(YAR_1047, SCOPE)
    out = dom_extract_segment(YAR_1047, SCOPE, known_store_refs={u.store_ref})
    assert out["decision"] == "reject" and out["reason_code"] == "REJECT_DUPLICATE"
    assert u.store_ref in out["derived_from"]  # адрес не исчезает


def test_seam_zero_llm_zero_stores():
    """RED→GREEN: 0 LLM-маркеров вызова в теле (структурный тест, не «не вызвали»), дельта .dom-memory = 0 (I1)."""
    from dom_memory import dom_extract_segment
    src = inspect.getsource(dom_extract_segment)
    body = re.sub(r'""".*?"""', "", src, flags=re.DOTALL).lower()
    assert not any(m in body for m in ("openai", ".generate(", "model(", "chat(", "completion", "invoke("))
    before = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    dom_extract_segment(YAR_1047, SCOPE)
    after = set(glob.glob(os.path.join(".dom-memory", "**", "*"), recursive=True))
    assert len(after - before) == 0
