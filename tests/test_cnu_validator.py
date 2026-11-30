#!/usr/bin/env python3
"""tests/test_cnu_validator.py — ЦНУ 5-level filter."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from cnu_validator import CNUEntry, CNURegistry, Verdict


def entry(**kw):
    return CNUEntry(
        name=kw.get("name", "test"),
        l1_artifact=kw.get("l1", "artifact"),
        l2_mechanism=kw.get("l2", "mechanism"),
        l3_process=kw.get("l3", "repeatable"),
        l4_risk=kw.get("l4", "prevents data loss"),
        l5_strategy=kw.get("l5", "improves quality every cycle"),
    )


class TestCNU:
    def test_full_entry_adopt(self):
        e = entry()
        v = e.evaluate()
        assert v == Verdict.ADOPT

    def test_missing_l4_reject_or_simplify(self):
        e = CNUEntry(name="x", l1_artifact="a", l2_mechanism="m",
                      l3_process="p", l4_risk="", l5_strategy="s")
        v = e.evaluate()
        assert v in (Verdict.REJECT, Verdict.SIMPLIFY)

    def test_missing_l5_defer(self):
        e = CNUEntry(name="x", l1_artifact="a", l2_mechanism="m",
                      l3_process="p", l4_risk="r", l5_strategy="")
        v = e.evaluate()
        assert v == Verdict.DEFER

    def test_empty_all_reject(self):
        e = CNUEntry(name="x", l1_artifact="", l2_mechanism="", l3_process="",
                      l4_risk="", l5_strategy="")
        v = e.evaluate()
        assert v == Verdict.REJECT

    def test_registry_register(self):
        reg = CNURegistry()
        e = entry()
        v = reg.register(e)
        assert v == Verdict.ADOPT
        assert len(reg.list()) == 1

    def test_known_entries_exist(self):
        from cnu_validator import KNOWN
        assert len(KNOWN) >= 3
        for name, e in KNOWN.items():
            assert isinstance(e, CNUEntry)
            v = e.evaluate()
            assert isinstance(v, Verdict)

    def test_known_grain_extractor_adopt(self):
        from cnu_validator import KNOWN
        if "grain_extractor" in KNOWN:
            assert KNOWN["grain_extractor"].evaluate() == Verdict.ADOPT

    def test_main_cli_no_crash(self):
        from cnu_validator import main
        rc = main(["--list"])
        assert rc == 0

    def test_verdict_enum(self):
        for v in ("ADOPT", "DEFER", "REJECT", "SIMPLIFY", "RESOLVE"):
            assert hasattr(Verdict, v)