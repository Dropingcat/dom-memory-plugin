"""Check the session feedback layer (AQ500).

Run: python -B tests/check_feedback.py

Covers:

1. injection + loads -> hit / miss labels, one row per step.
2. excess: a queued skill that was never loaded, once the step closes (a newer
   injection arrives, or 10 request turns pass).
3. silence: nothing queued, nothing loaded -> no attribution, delta 0.
4. weight deltas per skill: hit +0.05, miss -0.03, excess -0.02.
5. ``OutcomeTracker.update_weights_from_feedback``: the same deltas, clipped to the
   0..1 prior band, input mapping never mutated.
6. two sessions in one tracker never interfere (labels, turns, deltas).
7. the JSON sidecar round-trips between two hook processes, and the two CLI bridges
   (``queue_producer.py --session`` -> ``feedback_record.py --op load``) meet in the
   same session ledger.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The repo keeps two self-contained host trees: opencode/ (mockup/ + scripts/) and
# claude/ (mockup/ + scripts/ at its root).  The check runs in both.
PACKAGE_DIR = ROOT / "opencode"
if not (PACKAGE_DIR / "mockup").is_dir():
    PACKAGE_DIR = ROOT
SCRIPTS_DIR = PACKAGE_DIR / "scripts"
sys.path.insert(0, str(PACKAGE_DIR))

from mockup.feedback import (  # noqa: E402
    EXCESS_TURNS,
    FEEDBACK_DELTAS,
    FeedbackStore,
    InjectionRecord,
    LoadRecord,
    SessionTracker,
    StepLabels,
)
from mockup.skill_outcomes import (  # noqa: E402
    FEEDBACK_WEIGHT_DELTAS,
    OutcomeTracker,
    PRIOR_WEIGHT,
)


def check_hit_and_miss() -> None:
    """1. queued AND loaded -> hit; loaded BUT not queued -> miss."""
    tracker = SessionTracker()
    tracker.record_injection("ses-1", ["skill-a", "skill-b"], "step-1", "fp-1")
    load_a = tracker.record_load("ses-1", "skill-a")
    tracker.record_load("ses-1", "skill-c")

    assert load_a.via_queue is True, "via_queue is derived from the latest injection"
    labels = tracker.compute_labels("ses-1")
    assert len(labels) == 1, labels
    row = labels[0]
    assert row.step_id == "step-1", row
    assert row.hit == ["skill-a"], row
    assert row.miss == ["skill-c"], row
    # The step is still active: its unloaded queue is not an excess yet.
    assert row.excess == [], row
    assert row.silence is False, row
    assert abs(row.weight_delta - 0.02) < 1e-9, row.weight_delta

    # A load outside the queue is a miss even when the flag says otherwise: the sets
    # decide, not a caller-provided hint.
    hinted = SessionTracker()
    hinted.record_injection("ses-1", ["skill-a"], "step-1", "fp-1")
    hinted.record_load("ses-1", "skill-b", via_queue=True)
    row = hinted.compute_labels("ses-1")[0]
    assert row.hit == [] and row.miss == ["skill-b"], row


def check_excess() -> None:
    """2. queued but never loaded -> excess once the step closes."""
    # 2a. closed by a newer injection.
    tracker = SessionTracker()
    tracker.record_injection("ses-1", ["skill-a", "skill-b"], "step-1", "fp-1")
    tracker.record_load("ses-1", "skill-a")
    tracker.record_injection("ses-1", ["skill-d"], "step-2", "fp-2")
    rows = {row.step_id: row for row in tracker.compute_labels("ses-1")}
    assert rows["step-1"].hit == ["skill-a"], rows
    assert rows["step-1"].excess == ["skill-b"], rows
    assert rows["step-2"].excess == [], rows  # the active window is not closed

    # 2b. closed by the turn clock: 10 requests without a load.
    aged = SessionTracker()
    aged.record_injection("ses-1", ["skill-a"], "step-1", "fp-1")
    assert aged.compute_labels("ses-1")[0].excess == []
    aged.advance_turn("ses-1", EXCESS_TURNS - 1)
    assert aged.compute_labels("ses-1")[0].excess == [], "one turn short"
    aged.advance_turn("ses-1", 1)
    row = aged.compute_labels("ses-1")[0]
    assert row.excess == ["skill-a"], row
    assert row.hit == [] and row.miss == [], row

    # 2c. the same offer re-emitted (same step + fingerprint) does not close itself.
    reemitted = SessionTracker()
    reemitted.record_injection("ses-1", ["skill-a"], "step-1", "fp-1")
    reemitted.record_injection("ses-1", ["skill-a"], "step-1", "fp-1")
    assert reemitted.compute_labels("ses-1")[0].excess == []
    assert len(reemitted.injections) == 1, "a re-emission is an upsert, not a new step"


def check_silence() -> None:
    """3. no queue, no loads -> silence, weight delta 0."""
    tracker = SessionTracker()
    tracker.record_injection("ses-1", [], "step-1", "fp-1")
    row = tracker.compute_labels("ses-1")[0]
    assert row.silence is True, row
    assert row.hit == [] and row.miss == [] and row.excess == [], row
    assert row.weight_delta == 0.0, row
    assert tracker.weight_delta("ses-1") == {}, "silence recommends no change"

    # A silent step is closed like any other but still recommends nothing.
    tracker.advance_turn("ses-1", EXCESS_TURNS)
    assert tracker.weight_delta("ses-1") == {}
    assert tracker.compute_labels("ses-1")[0].silence is True


def check_weight_deltas() -> None:
    """4. per-skill recommendation vocabulary: +0.05 / -0.03 / -0.02 / 0."""
    assert FEEDBACK_DELTAS == {
        "hit": 0.05, "miss": -0.03, "excess": -0.02, "silence": 0.0,
    }, FEEDBACK_DELTAS
    assert FEEDBACK_WEIGHT_DELTAS == FEEDBACK_DELTAS, FEEDBACK_WEIGHT_DELTAS

    hit = SessionTracker()
    hit.record_injection("ses-1", ["skill-a"], "step-1", "fp-1")
    hit.record_load("ses-1", "skill-a")
    assert hit.weight_delta("ses-1") == {"skill-a": 0.05}, hit.weight_delta("ses-1")

    miss = SessionTracker()
    miss.record_injection("ses-1", [], "step-1", "fp-1")
    miss.record_load("ses-1", "skill-b")
    assert miss.weight_delta("ses-1") == {"skill-b": -0.03}, miss.weight_delta("ses-1")

    excess = SessionTracker()
    excess.record_injection("ses-1", ["skill-c"], "step-1", "fp-1")
    excess.advance_turn("ses-1", EXCESS_TURNS)
    assert excess.weight_delta("ses-1") == {"skill-c": -0.02}, excess.weight_delta("ses-1")

    # A skill can carry only one label per step, and a step's delta is the net sum.
    mixed = SessionTracker()
    mixed.record_injection("ses-1", ["skill-a", "skill-e"], "step-1", "fp-1")
    mixed.record_load("ses-1", "skill-a")
    mixed.record_load("ses-1", "skill-c")
    mixed.advance_turn("ses-1", EXCESS_TURNS)
    row = mixed.compute_labels("ses-1")[0]
    assert abs(row.weight_delta) < 1e-9, row.weight_delta
    assert mixed.weight_delta("ses-1") == {
        "skill-a": 0.05, "skill-c": -0.03, "skill-e": -0.02,
    }, mixed.weight_delta("ses-1")


def check_outcome_weights_from_feedback() -> None:
    """5. update_weights_from_feedback applies the deltas, clipped 0..1."""
    tracker = OutcomeTracker()
    labels = [
        StepLabels(step_id="step-1", hit=["skill-a"], miss=["skill-b"],
                   excess=["skill-c"], weight_delta=0.0),
    ]
    weights = tracker.update_weights_from_feedback(labels)
    assert weights["skill-a"] == 0.55, weights
    assert weights["skill-b"] == 0.47, weights
    assert weights["skill-c"] == 0.48, weights

    # Unseen skills start at the prior; the input mapping is never mutated.
    baseline = {"skill-a": 0.98, "skill-b": 0.01}
    clipped = tracker.update_weights_from_feedback(labels, baseline)
    assert clipped["skill-a"] == 1.0, clipped   # 0.98 + 0.05 clamps at the prior ceiling
    assert clipped["skill-b"] == 0.0, clipped   # 0.01 - 0.03 floors at 0
    assert clipped["skill-c"] == 0.48, clipped
    assert baseline == {"skill-a": 0.98, "skill-b": 0.01}, baseline
    assert OutcomeTracker().update_weights_from_feedback(
        [StepLabels(step_id="s", silence=True)]) == {}

    # Duck-typed rows (dicts) and the OutcomeTracker's own prior are honoured too.
    dict_weights = OutcomeTracker().update_weights_from_feedback(
        [{"hit": ["skill-x"], "miss": [], "excess": []}])
    assert dict_weights == {"skill-x": PRIOR_WEIGHT + 0.05}, dict_weights
    assert OutcomeTracker().update_weights_from_feedback([]) == {}


def check_sessions_isolated() -> None:
    """6. two sessions in one tracker do not interfere."""
    tracker = SessionTracker()
    tracker.record_injection("ses-1", ["skill-a"], "step-1", "fp-1")
    tracker.record_load("ses-1", "skill-a")
    tracker.record_injection("ses-2", ["skill-b"], "step-1", "fp-9")
    tracker.record_load("ses-2", "skill-c")
    tracker.advance_turn("ses-2", EXCESS_TURNS)

    labels_one = tracker.compute_labels("ses-1")
    labels_two = tracker.compute_labels("ses-2")
    assert labels_one[0].hit == ["skill-a"] and labels_one[0].miss == [], labels_one
    assert labels_one[0].excess == [], "ses-2's clock must not age ses-1"
    assert labels_two[0].hit == [] and labels_two[0].miss == ["skill-c"], labels_two
    assert labels_two[0].excess == ["skill-b"], labels_two

    assert tracker.weight_delta("ses-1") == {"skill-a": 0.05}
    assert tracker.weight_delta("ses-2") == {"skill-c": -0.03, "skill-b": -0.02}
    assert tracker.turn_of("ses-1") == 0 and tracker.turn_of("ses-2") == EXCESS_TURNS
    assert tracker.sessions() == ["ses-1", "ses-2"], tracker.sessions()


def check_store_roundtrip() -> None:
    """7. the sidecar carries one session between two "processes" (store instances)."""
    with tempfile.TemporaryDirectory(prefix="dom-feedback-") as scratch:
        root = Path(scratch)
        producer = FeedbackStore.for_session("ses-store", root=root)
        producer.record_injection(["skill-a", "skill-b"], "step-1", "fp-1")
        producer.record_load("skill-a")

        consumer = FeedbackStore.for_session("ses-store", root=root)
        rows = consumer.compute_labels()
        assert len(rows) == 1 and rows[0].hit == ["skill-a"], rows
        assert rows[0].miss == [], rows
        assert consumer.weight_delta() == {"skill-a": 0.05}, consumer.weight_delta()

        # A corrupt sidecar is an empty session, never an exception.
        consumer.path.write_text("{not json", encoding="utf-8")
        assert FeedbackStore.for_session("ses-store", root=root).compute_labels() == []
        assert FeedbackStore.for_session("ses-store", root=root).weight_delta() == {}


def run_python(script: Path, args, env) -> dict:
    result = subprocess.run(
        [sys.executable, "-B", str(script), *args],
        capture_output=True, text=True, encoding="utf-8", env=env, timeout=180,
    )
    assert result.returncode == 0, (args, result.returncode, result.stderr)
    payload = json.loads(result.stdout)
    assert payload.get("status") == "OK", (args, payload, result.stderr)
    return payload


def check_hook_bridge() -> None:
    """7b. queue_producer.py --session and feedback_record.py share one ledger."""
    with tempfile.TemporaryDirectory(prefix="dom-feedback-bridge-") as scratch:
        env = dict(os.environ)
        env["DOM_FEEDBACK_DIR"] = str(Path(scratch) / "feedback")
        env["DOM_SKILL_QUEUE_CACHE"] = str(Path(scratch) / "cache")
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        directory = str(Path(scratch) / "run")
        Path(directory).mkdir()
        step = {"step_id": "Рџ2", "title": "L2 V5 migration of the sqlite ledger",
                "cap": ["sqlite", "migration"]}
        produced = run_python(
            SCRIPTS_DIR / "queue_producer.py",
            ["--step", json.dumps(step, ensure_ascii=False),
             "--directory", directory, "--session", "ses-bridge"],
            env,
        )
        assert produced["queue"], produced

        loaded = run_python(
            SCRIPTS_DIR / "feedback_record.py",
            ["--op", "load", "--session", "ses-bridge",
             "--skill", produced["queue"][0], "--directory", directory],
            env,
        )
        assert loaded["via_queue"] is True, loaded

        labels = run_python(
            SCRIPTS_DIR / "feedback_record.py",
            ["--op", "labels", "--session", "ses-bridge", "--directory", directory],
            env,
        )
        row = labels["labels"][0]
        assert row["hit"] == [produced["queue"][0]], row
        assert row["miss"] == [], row

        delta = run_python(
            SCRIPTS_DIR / "feedback_record.py",
            ["--op", "delta", "--session", "ses-bridge", "--directory", directory],
            env,
        )
        assert delta["delta"] == {produced["queue"][0]: 0.05}, delta

        # Fail-open: a bad invocation still exits 0 with a JSON error.
        broken = subprocess.run(
            [sys.executable, "-B",
             str(SCRIPTS_DIR / "feedback_record.py"), "--op", "load"],
            capture_output=True, text=True, encoding="utf-8", env=env, timeout=180,
        )
        assert broken.returncode == 0, broken.returncode
        assert json.loads(broken.stdout).get("status") == "ERROR", broken.stdout


def check_records_are_frozen() -> None:
    """Records keep their declared shape and are immutable (no history rewriting)."""
    injection = InjectionRecord(
        session_id="ses-1", step_id="step-1", fingerprint="fp-1",
        queued_skills=["skill-a", "skill-a", ""], injected_at="t0")
    assert injection.queued_skills == ["skill-a"], injection.queued_skills
    load = LoadRecord(session_id="ses-1", skill_id="skill-a", via_queue=True)
    assert load.via_queue is True
    try:
        load.skill_id = "other"  # type: ignore[misc]
    except Exception:
        pass
    else:
        raise AssertionError("LoadRecord must be frozen")

    roundtrip = SessionTracker.from_dict(SessionTracker().to_dict())
    assert roundtrip.injections == () and roundtrip.loads == ()


def main() -> int:
    check_hit_and_miss()
    check_excess()
    check_silence()
    check_weight_deltas()
    check_outcome_weights_from_feedback()
    check_sessions_isolated()
    check_store_roundtrip()
    check_hook_bridge()
    check_records_are_frozen()
    print("PASS feedback: injection/load labels (hit/miss/excess/silence), "
          "weight deltas, session isolation, sidecar round-trip, hook bridge")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
