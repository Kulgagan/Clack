import pytest

from sidekick_brain.vision.coords import (
    CropTransform,
    Size,
    TurnGeometry,
    display_point_to_model,
    display_to_global,
    image_to_display,
    display_to_image,
    model_box_to_display,
    model_point_to_display,
    model_to_image,
    crop_model_point_to_display,
)
from sidekick_brain.vision.images import crop_image, model_image_size
from sidekick_brain.vision.snap import Element, snap_box, snap_point
from sidekick_brain.vision.strokes import classify, split_on_pauses

GEOM = TurnGeometry(image=Size(1280, 832), full=Size(3024, 1964), display=Size(1512, 982), coord_format="norm1000")


@pytest.mark.parametrize("fmt,xm,ym", [("norm1000", 500, 250), ("norm1", 0.5, 0.25), ("image_px", 640, 208)])
def test_formats(fmt, xm, ym):
    xi, yi = model_to_image(xm, ym, fmt, 1280, 832)
    assert (xi, yi) == pytest.approx((640, 208))


def test_round_to_multiple_of_32():
    assert model_image_size(3024, 1964, 1280, 32) == (1280, 832)
    assert model_image_size(2880, 1864, 1280, 32) == (1280, 832)
    w, h = model_image_size(2880, 1864, 1024, 32)
    assert w % 32 == 0 and h % 32 == 0 and w == 1024
    assert model_image_size(800, 600, 1280, 32) == (800, 608)  # never upscale


def test_image_display_round_trip_within_1pt():
    for xd, yd in [(0, 0), (100.5, 200.25), (1511, 981), (756, 491)]:
        xi, yi = display_to_image(xd, yd, GEOM.image, GEOM.display)
        x2, y2 = image_to_display(xi, yi, GEOM.image, GEOM.display)
        assert abs(x2 - xd) < 1 and abs(y2 - yd) < 1
        xm, ym = display_point_to_model(xd, yd, GEOM)
        x3, y3 = model_point_to_display(xm, ym, GEOM)
        assert abs(x3 - xd) < 1 and abs(y3 - yd) < 1


def test_clamping():
    x, y = model_point_to_display(1200, -50, GEOM)
    assert (x, y) == (1512, 0)


def test_box_normalized():
    b = model_box_to_display((800, 600, 200, 100), GEOM)
    assert b[0] < b[2] and b[1] < b[3]


def test_crop_mapping():
    tf = CropTransform(origin_f=(1000, 500), size_f=(512, 512), size_i=(256, 256))
    assert tf.to_full(128, 128) == (1256, 756)
    assert tf.from_full(1256, 756) == (128, 128)
    x, y = crop_model_point_to_display(500, 500, "norm1000", tf, GEOM.full, GEOM.display)
    assert (x, y) == pytest.approx((1256 / 2, 756 / 2))


def test_multi_display_offsets():
    assert display_to_global(10, 20, (1512, -200, 1920, 1080)) == (1522, -180)


def test_crop_image_sizes():
    from PIL import Image

    full = Image.new("RGB", (3024, 1964))
    crop, tf = crop_image(full, (820, 440, 1380, 600), outline_f=[(820, 440), (1380, 600)])
    assert crop.width % 32 == 0 and crop.height % 32 == 0
    assert max(crop.size) <= 768 and min(tf.size_f) >= 256


# ------------------------------------------------------------------- snap
def els():
    return [
        Element(1, "AXButton", (100, 100, 80, 24), title="Export"),
        Element(2, "AXButton", (100, 140, 80, 24), title="Save"),
        Element(3, "AXGroup", (0, 0, 1512, 900), title="Window"),  # container
    ]


def test_label_match_beats_distance():
    # point is closer to Save, but the label says Export
    r = snap_point((140, 138), "Export", els(), (1512, 982))
    assert r.snapped and r.element.title == "Export"


def test_container_excluded():
    r = snap_point((700, 500), "Window", els(), (1512, 982))
    assert not r.snapped


def test_threshold_no_label_far():
    r = snap_point((300, 300), "Something", els(), (1512, 982))
    assert not r.snapped and (r.x, r.y) == (300, 300)


def test_inside_snaps_to_center():
    r = snap_point((105, 105), "Export", els(), (1512, 982))
    assert r.snapped and (r.x, r.y) == (140, 112)


def test_empty_ax_list():
    r = snap_point((10, 10), "x", [], (1512, 982))
    assert not r.snapped


def test_snap_box():
    box, ok = snap_box((95, 95, 185, 128), els(), (1512, 982))
    assert ok and box == (94, 94, 186, 130)


# ---------------------------------------------------------------- strokes
def test_point():
    assert classify([(10, 10), (15, 12), (20, 15)]).kind == "point"


def test_circle():
    import math

    pts = [(200 + 60 * math.cos(a / 20 * 2 * math.pi), 200 + 40 * math.sin(a / 20 * 2 * math.pi)) for a in range(21)]
    s = classify(pts)
    assert s.kind == "circle"
    assert s.bbox == pytest.approx((140, 160, 260, 240), abs=1)


def test_scribble():
    s = classify([(0, 0), (100, 0), (0, 10), (100, 10)])
    assert s.kind == "scribble" and s.bbox == (-12, -12, 112, 22)


def test_ignore():
    assert classify([(0, 0), (30, 0), (45, 0)]).kind == "ignore"


def test_split_on_pauses():
    pts = [(0, 0, 0), (1, 1, 100), (2, 2, 500), (3, 3, 520)]
    assert [len(s) for s in split_on_pauses(pts)] == [2, 2]
