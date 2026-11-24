import json
from pathlib import Path

import pytest

from sidekick_brain import protocol as P

FIXTURES = Path(__file__).resolve().parents[2] / "protocol" / "fixtures"


def test_every_type_has_a_fixture():
    names = {p.stem for p in FIXTURES.glob("*.json")}
    assert set(P.SHELL_TYPES + P.BRAIN_TYPES) <= names


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.stem)
def test_fixture_decodes(path):
    data = json.loads(path.read_text())
    if data["type"] in P.SHELL_TYPES:
        msg = P.parse_shell_message(path.read_text())
    else:
        msg = P.parse_brain_message(path.read_text())
    assert msg.type == data["type"]
    # round trip
    again = json.loads(msg.model_dump_json(exclude_none=True))
    assert again["type"] == data["type"]
