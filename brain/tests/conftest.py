"""No test reaches the Mac's speakers: a speaker process that a test starts gets an output that keeps time without one (tests/no_hardware).

Used by: every test (pytest finds this file by its name).
"""

import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _no_hardware(monkeypatch):
    """In the environment, so that it also holds for a process that is started again."""
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(x for x in (str(Path(__file__).parent / "no_hardware"), os.environ.get("PYTHONPATH")) if x))
