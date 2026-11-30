"""Shared pytest setup for the Hermes port.

The tests import ``hermes.*`` from the plugin project root and pin the skill
roots to ``hermes/skills`` so the skill index is small and deterministic
(``collect_skills`` caches per root set, so the override must be set before
the first import).
"""
import os
import sys
from pathlib import Path

_PROJECT = Path(__file__).resolve().parents[2]
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))

os.environ.setdefault("DOM_SKILL_ROOTS", str(_PROJECT / "hermes" / "skills"))
# Tests must never autostart a memory in the repository by accident.
os.environ.setdefault("DOM_AUTOSTART", "0")
