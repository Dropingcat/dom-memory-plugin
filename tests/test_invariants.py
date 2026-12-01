#!/usr/bin/env python3
"""tests/test_invariants.py — DORC Observer 6 invariants."""
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from invariants import (
    ALL_INVARIANTS, check_all, check_I1_single_purpose, check_I2_no_duplication,
    check_I3_under_5pct, check_I4_no_extra_skills, check_I5_has_metrics,
    check_I6_fail_open, main, violations,
)


class TestI1:
    def test_empty_claims_ok(self):
        assert check_I1_single_purpose([]) is True

    def test_single_purpose_ok(self):
        claims = [{"anatomy": {"purpose": "spec_variant"}}]
        assert check_I1_single_purpose(claims) is True

    def test_multi_purpose_violation(self):
        claims = [{"anatomy": {"purpose": "spec_variant;decision"}}]
        assert check_I1_single_purpose(claims) is False

    def test_comma_separated_violation(self):
        claims = [{"anatomy": {"purpose": "checkpoint,decision"}}]
        assert check_I1_single_purpose(claims) is False

    def test_no_purpose_exempt(self):
        claims = [{"anatomy": {}}]
        assert check_I1_single_purpose(claims) is True


class TestI2:
    def test_no_dupes_ok(self):
        claims = [{"claim_id": "a"}, {"claim_id": "b"}]
        assert check_I2_no_duplication(claims) is True

    def test_duplicate_detected(self):
        claims = [{"claim_id": "a"}, {"claim_id": "a"}]
        assert check_I2_no_duplication(claims) is False

    def test_empty_ok(self):
        assert check_I2_no_duplication([]) is True


class TestI3:
    def test_under_threshold(self):
        snaps = [{"total_chars": 10000, "dom_chars": 400}]
        assert check_I3_under_5pct(snaps) is True

    def test_over_threshold(self):
        snaps = [{"total_chars": 10000, "dom_chars": 600}]
        assert check_I3_under_5pct(snaps) is False

    def test_zero_total_ok(self):
        assert check_I3_under_5pct([]) is True

    def test_boundary_exact_5pct(self):
        snaps = [{"total_chars": 10000, "dom_chars": 500}]
        assert check_I3_under_5pct(snaps) is False  # < 0.05, not <=


class TestI4:
    def test_all_in_catalog(self):
        snaps = [{"skills_injected": ["rga-analyst", "cnu-cycle"]}]
        assert check_I4_no_extra_skills(snaps, catalog=["rga-analyst", "cnu-cycle"]) is True

    def test_extra_skill_detected(self):
        snaps = [{"skills_injected": ["unknown-skill"]}]
        assert check_I4_no_extra_skills(snaps, catalog=["rga-analyst"]) is False

    def test_empty_injection_ok(self):
        assert check_I4_no_extra_skills([], catalog=[]) is True

    def test_string_injection_normalized(self):
        snaps = [{"skills_injected": "rga-analyst"}]
        assert check_I4_no_extra_skills(snaps, catalog=["rga-analyst"]) is True


class TestI5:
    def test_all_keys_present(self):
        metrics = {"grain_count": 1, "unique_grain_count": 1, "connection_count": 0,
                   "orphan_ratio": 0.0, "duplicate_rate": 0.0, "fractal_max_depth": 0,
                   "session_step_count": 10}
        assert check_I5_has_metrics(metrics) is True

    def test_missing_key(self):
        metrics = {"grain_count": 1}
        assert check_I5_has_metrics(metrics) is False

    def test_none_metrics_vacuous_pass(self):
        # No metrics provided = observer not configured = vacuous pass
        assert check_I5_has_metrics(None) is True

    def test_empty_dict_metrics_fails(self):
        assert check_I5_has_metrics({}) is False


class TestI6:
    def test_all_fail_open(self):
        hooks = [{"name": "h1", "has_try": True, "returns_zero": True}]
        assert check_I6_fail_open(hooks) is True

    def test_missing_try(self):
        hooks = [{"name": "h1", "has_try": False, "returns_zero": True}]
        assert check_I6_fail_open(hooks) is False

    def test_missing_return_zero(self):
        hooks = [{"name": "h1", "has_try": True, "returns_zero": False}]
        assert check_I6_fail_open(hooks) is False


class TestAggregate:
    def test_check_all_returns_6(self):
        results = check_all(claims=[], snapshots=[], hooks=[], metrics={})
        assert len(results) == 6
        for k in ("I1_single_purpose", "I2_no_duplication", "I3_under_5pct",
                  "I4_no_extra_skills", "I5_has_metrics", "I6_fail_open"):
            assert k in results

    def test_violations_detects_failures(self):
        results = {"I1_single_purpose": True, "I2_no_duplication": False, "I3_under_5pct": True,
                   "I4_no_extra_skills": True, "I5_has_metrics": True, "I6_fail_open": True}
        assert violations(results) == ["I2_no_duplication"]

    def test_all_pass_no_violations(self):
        results = {k: True for k in ALL_INVARIANTS}
        assert violations(results) == []

    def test_cli_main_quiet(self):
        rc = main(["--quiet"])
        assert rc == 0