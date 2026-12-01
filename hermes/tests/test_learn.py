"""Tests for the AQ500 mini-learner wired into feedback_record/gate_router.

Run: cd <project_root> && python -m pytest hermes/tests/test_learn.py -v
"""
import json
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

WEIGHTS = _PROJECT / "hermes" / "config" / "group_weights.json"


def _clear():
    try:
        (_PROJECT / "hermes" / "config" / "feedback.jsonl").write_text("", encoding="utf-8")
    except OSError:
        pass
    try:
        WEIGHTS.unlink()
    except OSError:
        pass


def test_learn_hit_moves_weight_above_prior(tmp_path, monkeypatch):
    from hermes.hooks import feedback_record as fb

    fb_file = tmp_path / "feedback.jsonl"
    w_file = tmp_path / "group_weights.json"
    monkeypatch.setattr(fb, "_FEEDBACK_LOG", fb_file)
    monkeypatch.setenv("HERMES_GROUP_WEIGHTS", str(w_file))

    fb.record("sqlite-migration", "inject", session_id="s-hit")
    fb.record("sqlite-migration", "load", session_id="s-hit")

    assert w_file.is_file(), "weights file should be created on first outcome"
    payload = json.loads(w_file.read_text(encoding="utf-8"))
    database = (payload.get("weights") or {}).get("databases") or (payload.get("weights") or {}).get("database")
    assert database is not None, "databases group weight should exist"
    w_after_hit = float(database["weight"])
    assert w_after_hit > 0.1 and w_after_hit < 0.5, "hit should lift the 0.1 new-group start"
    import math
    assert math.isclose(w_after_hit, 0.118, abs_tol=1e-9), "98*0.1 + 0.02*1 = 0.118 from a fresh group"


def test_learn_cross_process_scan_from_log(tmp_path, monkeypatch):
    """A load in a fresh process (empty memory set) still scores a hit by
    reading the inject line from the feedback log tail.
    """
    from hermes.hooks import feedback_record as fb

    fb_file = tmp_path / "feedback.jsonl"
    w_file = tmp_path / "group_weights.json"
    monkeypatch.setattr(fb, "_FEEDBACK_LOG", fb_file)
    monkeypatch.setenv("HERMES_GROUP_WEIGHTS", str(w_file))
    fb_file.write_text(
        json.dumps({"ts": "2026-11-30T10:00:00", "skill": "sqlite-migration", "action": "inject",
                    "session_id": "s-cold", "duration_ms": 0.0, "message": "queue built: 1 item(s)",
                    "principal": "gate_router"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    fb.record("sqlite-migration", "load", session_id="s-cold")

    payload = json.loads(w_file.read_text(encoding="utf-8"))
    database = (payload.get("weights") or {}).get("databases")
    assert database is not None and float(database["weight"]) > 0.1, (
        "cross-process hit must lift the 0.1 new-group start (detector: journal scan)")


def test_learn_miss_moves_weight_down(tmp_path, monkeypatch):
    from hermes.hooks import feedback_record as fb

    fb_file = tmp_path / "feedback.jsonl"
    w_file = tmp_path / "group_weights.json"
    monkeypatch.setattr(fb, "_FEEDBACK_LOG", fb_file)
    monkeypatch.setenv("HERMES_GROUP_WEIGHTS", str(w_file))

    fb.record("ghost-skill", "inject", session_id="s-miss")
    fb.record("other-unassigned-skill", "load", session_id="s-miss")

    payload = json.loads(w_file.read_text(encoding="utf-8"))
    general = (payload.get("weights") or {}).get("general")
    assert general is not None and float(general["weight"]) < 0.5


def test_metrics_emit_miss_denominator(tmp_path):
    """F-001: inject alone must no longer force queue_hit_rate to 1.0; an
    emit_miss line lowers it, and queue_coverage stays honest (queued/injected).
    """
    from hermes.hooks.metrics import get_computational

    (tmp_path / "feedback.jsonl").write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in [
            {"ts": "2026-11-30T10:00:00", "skill": "sqlite-migration", "action": "inject"},
            {"ts": "2026-11-30T10:01:00", "skill": "emit_miss:sqlite", "action": "inject_miss"},
            {"ts": "2026-11-30T10:02:00", "skill": "sqlite-migration", "action": "hit"},
        ]),
        encoding="utf-8",
    )
    result = get_computational(tmp_path)
    assert result["queue_hit_rate"] == 1 / 2, "emit_miss must lower coverage below 1.0"
    assert result["queue_coverage"] == 1.0, "coverage (queued/injected) stays honest"
    assert result["emit_miss_events"] == 1


def test_metrics_no_miss_reads_none(tmp_path):
    from hermes.hooks.metrics import get_computational

    (tmp_path / "feedback.jsonl").write_text(
        json.dumps({"ts": "2026-11-30T10:00:00", "skill": "sqlite-migration", "action": "inject"},
                   ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    result = get_computational(tmp_path)
    assert result["queue_hit_rate"] == 1.0 and result["emit_miss_events"] == 0


def test_feedback_query_hides_learner_lines(tmp_path, monkeypatch):
    from hermes.hooks import feedback_record as fb

    fb_file = tmp_path / "feedback.jsonl"
    monkeypatch.setattr(fb, "_FEEDBACK_LOG", fb_file)
    fb_file.write_text(
        "\n".join(
            json.dumps(e, ensure_ascii=False)
            for e in [
                {"ts": "2026-11-30T10:00:00", "skill": "dom-memory", "action": "inject"},
                {"ts": "2026-11-30T10:01:00", "skill": "tau_gate", "action": "skip"},
                {"ts": "2026-11-30T10:02:00", "skill": "sqlite-migration", "action": "hit"},
            ]
        ),
        encoding="utf-8",
    )

    rows = fb.query()
    assert all(row["action"] not in ("hit", "miss") for row in rows), "query hides learner lines by default"
    visible = [r for r in fb.query(limit=10) if r["action"] not in ("hit", "miss")]
    assert len(visible) == 2
    computed = fb.stats()
    assert computed["total"] == 2


def test_learner_never_raises_from_record(monkeypatch):
    from hermes.hooks import feedback_record as fb

    entry = fb.record("dom-memory", "inject", session_id="s-safe", message="ok")
    assert isinstance(entry, dict) and entry["action"] == "inject"

    def boom(*args, **kwargs):
        raise RuntimeError("must not escape")

    monkeypatch.setattr(fb, "_learn_from_event", boom, raising=False)
    second = fb.record("sqlite-migration", "load", session_id="s-safe")
    assert isinstance(second, dict)


def test_phase_unknown_constant():
    from hermes.hooks.metrics import PHASE_UNKNOWN

    assert PHASE_UNKNOWN == "unknown"


def test_f005_new_group_starts_low_and_floor(tmp_path, monkeypatch):
    """F-005: brand-new groups start at 0.1 (not the legacy 0.5 prior) and a
    20-miss decay-only trajectory lands below 0.2 without dropping under 0.05."""
    from hermes.engine.skill_group import GroupSelector

    w_file = tmp_path / "group_weights.json"
    monkeypatch.setenv("HERMES_GROUP_WEIGHTS", str(w_file))
    sel = GroupSelector(("databases", "general"), weights_path=w_file)
    sel.record_outcome("databases", "sqlite-migration", hit=False)
    w_first = sel.weight_for("databases")
    assert 0.09 <= w_first <= 0.11, f"new group start should be 0.1, got {w_first}"

    for _ in range(19):
        sel.record_outcome("databases", "sqlite-migration", hit=False)
    w20 = sel.weight_for("databases")
    assert w20 < 0.2, f"20 misses must pull the weight under 0.2 (got {w20})"
    assert w20 >= 0.05, f"decay-only floor 0.05 violated (got {w20})"

    # a single hit lifts the floor-bound weight back up
    sel.record_outcome("databases", "sqlite-migration", hit=True)
    assert sel.weight_for("databases") > w20

    # miss-only 60 rounds still never sinks under the floor
    sel4 = GroupSelector(("general",), weights_path=w_file)
    for _ in range(60):
        sel4.record_outcome("general", "ghost-skill", hit=False)
    assert sel4.weight_for("general") >= 0.05


def test_f005_weights_persist_env_path(tmp_path, monkeypatch):
    from hermes.engine.skill_group import GroupSelector

    w_file = tmp_path / "group_weights.json"
    monkeypatch.setenv("HERMES_GROUP_WEIGHTS", str(w_file))
    sel = GroupSelector(("novelty",), weights_path=w_file)
    sel.record_outcome("novelty", "some-skill", hit=False)
    assert w_file.is_file(), "env-resolved weights path is written on first outcome"
    payload = json.loads(w_file.read_text(encoding="utf-8"))
    assert float((payload.get("weights") or {}).get("novelty", {}).get("weight", 1.0)) < 0.12
