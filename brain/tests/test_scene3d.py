import json
import math
from pathlib import Path

import pytest

from sidekick_brain.scene3d.validate import SceneInvalid, validate_scene

PROMPT = Path(__file__).resolve().parents[1] / "sidekick_brain" / "prompt" / "scene_prompt.md"


def lamp():
    text = PROMPT.read_text()
    start = text.index('{"title":"Desk lamp"')
    return json.loads(text[start:])


def part(i, **kw):
    d = {"id": f"p{i}", "name": f"Part {i}", "description": "A part.", "shape": {"type": "box", "width": 1, "height": 1, "depth": 1}, "position": [i, 0, 0]}
    d.update(kw)
    return d


def test_prompt_example_is_valid():
    scene, bb = validate_scene(lamp())
    assert len(scene["parts"]) == 6
    assert max(bb.size) == pytest.approx(10.0)


def test_camera_fit_centered_and_scaled():
    s = {"title": "Row", "parts": [part(i) for i in range(4)]}
    scene, bb = validate_scene(s)
    # extent along x is 4 (from -0.5 to 3.5) -> scaled to 10, centered
    assert bb.size[0] == pytest.approx(10.0)
    assert bb.center == pytest.approx((0, 0, 0))
    assert scene["parts"][0]["shape"]["width"] == pytest.approx(2.5)


def test_rotation_in_bbox():
    s = {"title": "Rot", "parts": [part(0, shape={"type": "cylinder", "radiusTop": 0.1, "radiusBottom": 0.1, "height": 4}, rotation=[0, 0, 90])] + [part(i, position=[0, 0, 0]) for i in range(1, 4)]}
    s["parts"][1]["id"] = "a"
    s["parts"][2]["id"] = "b"
    s["parts"][3]["id"] = "c"
    scene, bb = validate_scene(s)
    assert bb.size[0] == pytest.approx(10.0)  # the rotated shaft dominates along x


def test_duplicate_ids_fail():
    s = {"title": "Dup", "parts": [part(0), part(1), part(2), part(2)]}
    with pytest.raises(SceneInvalid) as e:
        validate_scene(s)
    assert "duplicate" in str(e.value)


def test_nan_fails():
    s = {"title": "NaN", "parts": [part(0, position=[math.nan, 0, 0]), part(1), part(2), part(3)]}
    with pytest.raises(SceneInvalid):
        validate_scene(s)


def test_too_many_parts_fail():
    with pytest.raises(SceneInvalid):
        validate_scene({"title": "Many", "parts": [part(i) for i in range(61)]})
    with pytest.raises(SceneInvalid):
        validate_scene({"title": "Few", "parts": [part(i) for i in range(3)]})


def test_unknown_shape_fails():
    s = {"title": "X", "parts": [part(0, shape={"type": "teapot", "size": 1}), part(1), part(2), part(3)]}
    with pytest.raises(SceneInvalid):
        validate_scene(s)


def test_negative_size_fails():
    s = {"title": "X", "parts": [part(0, shape={"type": "sphere", "radius": -1}), part(1), part(2), part(3)]}
    with pytest.raises(SceneInvalid):
        validate_scene(s)


def test_too_many_points_decimated_to_64():
    pts = [[1, i] for i in range(200)]
    s = {"title": "X", "parts": [part(0, shape={"type": "lathe", "points": pts}), part(1), part(2), part(3)]}
    scene, _ = validate_scene(s)
    out = scene["parts"][0]["shape"]["points"]
    assert len(out) == 64
    assert out[0][1] < out[-1][1]  # order and endpoints kept


def test_bad_annotation_dropped_and_description_trimmed():
    long = " ".join(["word"] * 40)
    s = {"title": "X", "parts": [part(0, description=long), part(1), part(2), part(3)],
         "annotations": [{"partId": "p1", "text": "ok"}, {"partId": "nope", "text": "bad"}]}
    scene, _ = validate_scene(s)
    assert [a["partId"] for a in scene["annotations"]] == ["p1"]
    assert len(scene["parts"][0]["description"].split()) == 25
