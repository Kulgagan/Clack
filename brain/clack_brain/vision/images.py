"""Model image and crop construction (BUILD.md 10.2 and 12).

Turns the shell's full-resolution screenshot ("F" pixels) into the downscaled
image the model sees, and builds zoomed crops (for circled regions and zoom
refine) together with the transform that maps crop coordinates back to F.

Calls: Pillow (decode, resize, crop, draw), vision.coords.CropTransform.
Needs: base64 JPEG screenshots from the shell (turn.screenshot / capture.result).
Used by: turn.py (model image, stroke crops), pointing.py (zoom refine), agents/loop.py
    (agent screenshots and zoom-refined clicks).
"""

from __future__ import annotations

import base64
import io
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw

from .coords import CropTransform


def round_to_multiple(v: float, multiple: int) -> int:
    """Round to the nearest multiple (at least one multiple).

    Calls: nothing. Needs: nothing from other files.
    """
    return max(multiple, int(round(v / multiple)) * multiple)


def model_image_size(w: int, h: int, max_side: int = 1280, multiple: int = 32) -> tuple[int, int]:
    """Scale so the longest side is `max_side` (never upscale), keep the aspect
    ratio, then round each side to a multiple of `multiple`.

    Example: 3024x1964 px (1512x982 pt) -> 1280x832.

    Calls: round_to_multiple. Needs: max_side / multiple from the model spec
        (config/models.toml: max_image_side, image_multiple).
    """
    scale = min(1.0, max_side / max(w, h))
    return round_to_multiple(w * scale, multiple), round_to_multiple(h * scale, multiple)


def decode_jpeg_b64(b64: str) -> Image.Image:
    """Decode a base64 JPEG into an RGB Pillow image.

    Calls: Pillow. Needs: the base64 string sent by the shell's ScreenCapture.swift.
    """
    img = Image.open(io.BytesIO(base64.b64decode(b64)))
    img.load()
    return img.convert("RGB")


def make_model_image(full: Image.Image, max_side: int = 1280, multiple: int = 32) -> Image.Image:
    """Downscale the full screenshot to the model image size (returns it unchanged if equal).

    Calls: model_image_size, resize_lanczos. Needs: max_side / multiple from the model spec.
    """
    wi, hi = model_image_size(full.width, full.height, max_side, multiple)
    if (wi, hi) == full.size:
        return full
    return resize_lanczos(full, (wi, hi))


RESIZE_BANDS = 4  # threads for big resizes (the M3 has 4 performance cores)
_resize_pool: ThreadPoolExecutor | None = None


def resize_lanczos(img: Image.Image, size: tuple[int, int], bands: int = RESIZE_BANDS) -> Image.Image:
    """Lanczos resize, split into horizontal bands resized on threads (Pillow releases the GIL while it
    resamples). Each band reads its own rows of the source through `box`, at the same scale, so the
    result is pixel-for-pixel what a single resize gives (tests/test_vision.py checks this on noise),
    in about a third of the time: 13 ms instead of 44 for a Retina screenshot, on every turn.

    Calls: Pillow resize / paste, a shared ThreadPoolExecutor. Needs: nothing from other files.
    """
    global _resize_pool
    w, h = size
    if bands < 2 or h < bands * 16 or img.width * img.height < 1_000_000:
        return img.resize(size, Image.Resampling.LANCZOS)
    if _resize_pool is None:
        _resize_pool = ThreadPoolExecutor(RESIZE_BANDS, thread_name_prefix="resize")
    sy = img.height / h
    edges = [round(h * i / bands) for i in range(bands + 1)]

    def band(i: int) -> Image.Image:
        """Rows edges[i]..edges[i+1] of the output. Calls: Pillow resize."""
        y0, y1 = edges[i], edges[i + 1]
        return img.resize((w, y1 - y0), Image.Resampling.LANCZOS, box=(0, y0 * sy, img.width, y1 * sy))

    out = Image.new(img.mode, size)
    for i, part in enumerate(_resize_pool.map(band, range(bands))):
        out.paste(part, (0, edges[i]))
    return out


def crop_box_for_region(
    box_f: tuple[float, float, float, float],
    full_w: int,
    full_h: int,
    pad: float = 0.2,
    min_side: int = 256,
) -> tuple[int, int, int, int]:
    """Pad a region (F pixels) by `pad` on each side, grow to `min_side`, clamp.

    Calls: nothing. Needs: nothing from other files.
    """
    x1, y1, x2, y2 = box_f
    w, h = x2 - x1, y2 - y1
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    w = max(w * (1 + 2 * pad), min_side)
    h = max(h * (1 + 2 * pad), min_side)
    w, h = min(w, full_w), min(h, full_h)
    left = min(max(0, cx - w / 2), full_w - w)
    top = min(max(0, cy - h / 2), full_h - h)
    return int(round(left)), int(round(top)), int(round(left + w)), int(round(top + h))


def crop_image(
    full: Image.Image,
    box_f: tuple[float, float, float, float],
    *,
    pad: float = 0.2,
    min_side: int = 256,
    max_side: int = 768,
    multiple: int = 32,
    outline_f: list[tuple[float, float]] | None = None,
) -> tuple[Image.Image, CropTransform]:
    """Crop a region of F for the model. Returns the crop image and its transform.

    Optionally draws the user's stroke outline (red) on the crop.

    Calls: crop_box_for_region, model_image_size, coords.CropTransform (and its
        from_full to place the outline), Pillow.
    Needs: the full screenshot and a region in F pixels (from the stroke bbox in turn.py).
    """
    l, t, r, b = crop_box_for_region(box_f, full.width, full.height, pad, min_side)
    crop = full.crop((l, t, r, b))
    wi, hi = model_image_size(crop.width, crop.height, max_side, multiple)
    crop = crop.resize((wi, hi), Image.Resampling.LANCZOS)
    tf = CropTransform(origin_f=(l, t), size_f=(r - l, b - t), size_i=(wi, hi))
    if outline_f and len(outline_f) > 1:
        d = ImageDraw.Draw(crop)
        pts = [tf.from_full(x, y) for x, y in outline_f]
        d.line(pts, fill=(255, 64, 64), width=2)
    return crop, tf


# The user's circle as image 2 (turn.py _stroke_parts). Reading it is prefill on the 9B: a 768 px crop was
# up to about 450 image tokens and 3.5 s, and it was read after release, so circled turns started late.
# A big circle shown at 768 px is barely sharper than image 1 already is (a 920 pt circle: 0.8 px per pt
# against 0.68), so it is only sent when it adds real detail, and at most 512 px (about 250 tokens).
CIRCLE_CROP_MAX = 512
CIRCLE_MIN_DETAIL = 1.5  # times sharper than image 1, or no image 2 (the circle's coordinates are still given)


def circle_crop(full: Image.Image, box_f: tuple[float, float, float, float], image_w: int,
                outline_f: list[tuple[float, float]] | None = None) -> Image.Image | None:
    """The close-up of a circled region for the model, or None when it would not be at least
    CIRCLE_MIN_DETAIL times sharper than the same region in image 1 (image_w pixels wide).

    Calls: crop_box_for_region, crop_image. Needs: the full screenshot and the region in F pixels.
    """
    l, t, r, b = crop_box_for_region(box_f, full.width, full.height)
    side_f = max(r - l, b - t, 1)
    detail = min(CIRCLE_CROP_MAX, side_f) / (side_f * image_w / full.width)
    if detail < CIRCLE_MIN_DETAIL:
        return None
    crop, _ = crop_image(full, box_f, outline_f=outline_f, max_side=CIRCLE_CROP_MAX)
    return crop


def centered_crop(
    full: Image.Image, cx_f: float, cy_f: float, side: int = 512
) -> tuple[Image.Image, CropTransform]:
    """Square crop of `side` F pixels centered on a point, clamped to the image.

    Calls: coords.CropTransform, Pillow. Needs: a point in F pixels (zoom refine
        in pointing.py and agents/loop.py).
    """
    side_w, side_h = min(side, full.width), min(side, full.height)
    left = min(max(0, cx_f - side_w / 2), full.width - side_w)
    top = min(max(0, cy_f - side_h / 2), full.height - side_h)
    box = (int(left), int(top), int(left) + side_w, int(top) + side_h)
    crop = full.crop(box)
    return crop, CropTransform(origin_f=(box[0], box[1]), size_f=(side_w, side_h), size_i=(side_w, side_h))
