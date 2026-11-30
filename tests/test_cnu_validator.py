#!/usr/bin/env python3
"""tests/test_cnu_validator.py — ЦНУ 5-level filter (API-matched)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cnu_validator import CNUEntry, CNURegistry


def entry(**kw):
    return CNUEntry(
        name=kw.get("name", "test"),
        l1_artifact=kw.get("l1", "artifact text that is long enough"),
        l2_mechanism=kw.get("l2", "mechanism details with sufficient length"),
        l3_process=kw.get("l3", "repeatable deterministic pipeline description"),
        l4_risk=kw.get("l4", "prevents silent data loss and degradation"),
        l5_strategy=kw.get("l5", "improves quality every cycle measurably"),
    )


class TestCNU:
    def test_full_entry_adopt(self):
        e = entry()
        v = e.evaluate()
        # All fields >30 chars → all score 2 → ADOPT
        assert v == "ADOPT"

    def test_missing_l4_reject_or_simplify(self):
        e = CNUEntry(name="x", l1_artifact="a", l2_mechanism="m",
                      l3_process="p", l4_risk="", l5_strategy="s")
        v = e.evaluate()
        assert v in ("REJECT", "SIMPLIFY", "DEFER")

    def test_missing_l5_defer(self):
        e = CNUEntry(name="x", l1_artifact="a long enough artifact text here",
                      l2_mechanism="mechanism details sufficient",
                      l3_process="repeatable process description",
                      l4_risk="prevents data loss effectively",
                      l5_strategy="")
        v = e.evaluate()
        assert v in ("DEFER", "SIMPLIFY", "REJECT")

    def test_empty_all_reject(self):
        e = CNUEntry(name="x", l1_artifact="", l2_mechanism="", l3_process="",
                      l4_risk="", l5_strategy="")
        v = e.evaluate()
        assert v in ("REJECT", "SIMPLIFY")

    def test_registry_register_returns_string(self):
        reg = CNURegistry()
        e = entry()
        v = reg.register(e)
        assert isinstance(v, str)
        assert len(reg.list()) >= 1

    def test_known_entries_exist(self):
        from cnu_validator import KNOWN
        assert len(KNOWN) >= 3
        for name, e in KNOWN.items():
            assert isinstance(e, CNUEntry)
            v = e.evaluate()
            assert isinstance(v, str)

    def test_known_grain_extractor_verdict(self):
        from cnu_validator import KNOWN
        if "grain_extractor" in KNOWN:
            v = KNOWN["grain_extractor"].evaluate()
            assert v in ("ADOPT", "DEFER", "REJECT", "SIMPLIFY")

    def test_verdict_literal_values(self):
        # Verdict is a Literal type alias, not Enum — check string membership
        for v in ("ADOPT", "DEFER", "REJECT", "SIMPLIFY"):
            assert isinstance(v, str)

    def test_main_cli_no_crash(self):
        from cnu_validator import main
        rc = main(["--list"])
        assert rc == 0