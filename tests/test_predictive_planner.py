#!/usr/bin/env python3
"""tests/test_predictive_planner.py"""
import sys; from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from predictive_planner import NextStepPredictor, ActionInterpreter, ActionCandidate


class TestPredictor:
    def test_predict_returns_3(self):
        p = NextStepPredictor()
        c = p.predict("П1")
        assert len(c) == 3

    def test_no_blockers_high_confidence(self):
        p = NextStepPredictor()
        c = p.predict("П1", blockers=[])
        assert c[0].confidence >= 0.8

    def test_blocker_lowers_confidence(self):
        p = NextStepPredictor()
        c = p.predict("П1", blockers=["missing data"])
        assert c[0].confidence < 0.8

    def test_candidate_has_required_fields(self):
        p = NextStepPredictor()
        c = p.predict("П2")
        for cand in c:
            assert cand.step_id
            assert cand.title
            assert 0.0 <= cand.confidence <= 1.0

    def test_interpreter_finds_step(self):
        assert ActionInterpreter.interpret("start П1 now", ["П1", "П2"]) == "П1"

    def test_interpreter_empty_returns_none(self):
        assert ActionInterpreter.interpret("", ["П1"]) is None

    def test_interpreter_no_match_returns_first(self):
        assert ActionInterpreter.interpret("unknown", ["П3", "П4"]) == "П3"

    def test_cli_json(self):
        from predictive_planner import main
        assert main(["--current", "П1", "--json"]) == 0

    def test_json_output_structure(self):
        from predictive_planner import main
        import io, contextlib, json
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main(["--current", "П1", "--json"])
        data = json.loads(buf.getvalue())
        assert "candidates" in data
        assert len(data["candidates"]) == 3