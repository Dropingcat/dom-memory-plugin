"""G5 VERSION triple: root, hermes/, opencode/ VERSION files must be one source.

Run: cd <project_root> && python -m pytest hermes/tests/test_version_triple.py -v
"""
import re
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[3]

VERSION_PATHS = [
    _PROJECT / "VERSION",
    _PROJECT / "hermes" / "VERSION",
    _PROJECT / "opencode" / "VERSION",
]


def _read_version(path: Path) -> str:
    text = path.read_text(encoding="utf-8").strip()
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", text)
    assert m, f"{path} is not a semver line: {text!r}"
    return f"{m.group(1)}.{m.group(2)}.{m.group(3)}"


def test_version_triple_is_one_source():
    """G5: the three VERSION copies drifted 0.3.2/0.3.1 before; they must agree."""
    found = [p for p in VERSION_PATHS if p.is_file()]
    assert len(found) == 3, f"VERSION files missing: {sorted(p.name for p in VERSION_PATHS if p not in found)}"
    versions = {p.name: _read_version(p) for p in found}
    distinct = set(versions.values())
    assert len(distinct) == 1, f"VERSION drift {versions}"
    assert next(iter(distinct)) == "0.3.2", "single source must be 0.3.2 until the v0.4.0 gate commit"


def test_version_triple_no_drift_after_change():
    """Future bumps must change all three together (machine-checked sentinel)."""
    triple = {p.name: p.read_text(encoding="utf-8").strip() for p in VERSION_PATHS if p.is_file()}
    assert len(set(triple.values())) == 1, triple
