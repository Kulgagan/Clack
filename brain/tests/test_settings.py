"""Settings: the buddy color is checked, normalized, saved and pushed like any other setting."""

import pytest

from clack_brain.server import Brain
from clack_brain.settings import DEFAULTS, Settings, normalize_hex_color


def test_normalize_hex_color():
    assert normalize_hex_color("#ff5a36") == "#FF5A36"
    assert normalize_hex_color("3ba7ff") == "#3BA7FF"
    assert normalize_hex_color(" #abc ") == "#AABBCC"
    for bad in ("", "#", "#12345", "#FF5A3600", "red", "#GGGGGG", "#ff5a36;", None):
        with pytest.raises(ValueError):
            normalize_hex_color(bad)


def test_buddy_color_set_saves_and_notifies(tmp_path):
    path = tmp_path / "settings.toml"
    s = Settings(path)
    assert s.get("buddy.color") == DEFAULTS["buddy"]["color"]
    seen = []
    s.on_change(lambda k, v: seen.append((k, v)))
    s.set("buddy.color", "#3ba7ff")
    assert seen == [("buddy.color", "#3BA7FF")]
    assert Settings(path).get("buddy.color") == "#3BA7FF"


def test_bad_buddy_color_is_refused_and_changes_nothing(tmp_path):
    s = Settings(tmp_path / "settings.toml")
    s.set("buddy.color", "#2FD4A3")
    seen = []
    s.on_change(lambda k, v: seen.append((k, v)))
    with pytest.raises(ValueError):
        s.set("buddy.color", "blue")
    assert s.get("buddy.color") == "#2FD4A3"
    assert seen == []


def test_hand_edited_bad_color_falls_back_to_default(tmp_path):
    path = tmp_path / "settings.toml"
    path.write_text('[buddy]\ncolor = "nope"\n\n[voice]\nspeed = 1.2\n')
    s = Settings(path)
    assert s.get("buddy.color") == DEFAULTS["buddy"]["color"]
    assert s.get("voice.speed") == 1.2


def test_buddy_color_is_pushed_to_the_shell():
    assert "buddy.color" in Brain.SHELL_KEYS
