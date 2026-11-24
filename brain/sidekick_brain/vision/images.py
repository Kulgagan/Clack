"""Model image and crop construction (BUILD.md 10.2 and 12)."""

from __future__ import annotations

import base64
import io

from PIL import Image, ImageDraw

from .coords import CropTransform


def round_to_multiple(v: float, multiple: int) -> int:
    return max(multiple, int(round(v / multiple)) * multiple)


def model_image_size(w: int, h: int, max_side: int = 1280, multiple: int = 32) -> tuple[int, int]:
    """Scale so the longest side is `max_side` (never upscale), keep the aspect
    ratio, then round each side to a multiple of `multiple`.

    Example: 3024x1964 px (1512x982 pt) -> 1280x832.
    """
    scale = min(1.0, max_side / max(w, h))
    return round_to_multiple(w * scale, multiple), round_to_multiple(h * scale, multiple)


def decode_jpeg_b64(b64: str) -> Image.Image:
    img = Image.open(io.BytesIO(base64.b64decode(b64)))
    img.load()
    return img.convert("RGB")


def encode_jpeg(img: Image.Image, quality: int = 85) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def make_model_image(full: Image.Image, max_side: int = 1280, multiple: int = 32) -> Image.Image:
    wi, hi = model_image_size(full.width, full.height, max_side, multiple)
    if (wi, hi) == full.size:
        return full
    return full.resize((wi, hi), Image.Resampling.LANCZOS)


def crop_box_for_region(
    box_f: tuple[float, float, float, float],
    full_w: int,
    full_h: int,
    pad: float = 0.2,
    min_side: int = 256,
) -> tuple[int, int, int, int]:
    """Pad a region (F pixels) by `pad` on each side, grow to `min_side`, clamp."""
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
    """Crop a region of F for the model. Returns the crop image and its transform."""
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


def centered_crop(
    full: Image.Image, cx_f: float, cy_f: float, side: int = 512
) -> tuple[Image.Image, CropTransform]:
    """Square crop of `side` F pixels centered on a point, clamped to the image."""
    side_w, side_h = min(side, full.width), min(side, full.height)
    left = min(max(0, cx_f - side_w / 2), full.width - side_w)
    top = min(max(0, cy_f - side_h / 2), full.height - side_h)
    box = (int(left), int(top), int(left) + side_w, int(top) + side_h)
    crop = full.crop(box)
    return crop, CropTransform(origin_f=(box[0], box[1]), size_f=(side_w, side_h), size_i=(side_w, side_h))
