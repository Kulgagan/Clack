"""Coordinate conversions between model (M), model image (I), full capture (F)
and display-local points (D). Pure functions (BUILD.md 10.1).

M->I  norm1000: xi = xm/1000*Wi       norm1: xi = xm*Wi      image_px: xi = xm
I->D  xd = xi * Wd/Wi
F->D  xd = xf * Wd/Wf
D->G  xg = frame_global.x + xd   (done in the shell, mirrored here for tests)

Calls: nothing outside the standard library.
Needs: the model's coord_format (config/models.toml via llm/profiles.py) and the
    sizes the shell reports with each screenshot.
Used by: turn.py and agents/loop.py (convert tags to display points),
    vision/images.py (CropTransform), prompt/builder.py (coord_spec,
    format_model_number). The shell does D->G in DisplayMap.swift.
"""

from __future__ import annotations

from dataclasses import dataclass

COORD_FORMATS = ("norm1000", "norm1", "image_px")


@dataclass(frozen=True)
class Size:
    """A width and height. Calls: nothing. Needs: nothing."""

    w: float
    h: float


@dataclass(frozen=True)
class TurnGeometry:
    """Everything needed to map model coordinates to display points for a turn.

    Calls: nothing. Needs: sizes from the screenshot (turn.py builds it).
    """

    image: Size  # I: model image pixels (Wi, Hi)
    full: Size  # F: native capture pixels (Wf, Hf)
    display: Size  # D: display points (Wd, Hd)
    coord_format: str = "norm1000"


@dataclass(frozen=True)
class CropTransform:
    """Maps crop-image pixels back to full-capture pixels.

    origin_f: top-left of the crop in F pixels. size_f: crop size in F pixels.
    size_i: size of the crop image sent to the model.

    Calls: nothing. Needs: values from vision/images.py when it makes the crop.
    """

    origin_f: tuple[float, float]
    size_f: tuple[float, float]
    size_i: tuple[float, float]

    def to_full(self, xc: float, yc: float) -> tuple[float, float]:
        """Crop-image pixel -> full-capture pixel. Calls: nothing. Needs: nothing."""
        sx = self.size_f[0] / self.size_i[0]
        sy = self.size_f[1] / self.size_i[1]
        return self.origin_f[0] + xc * sx, self.origin_f[1] + yc * sy

    def from_full(self, xf: float, yf: float) -> tuple[float, float]:
        """Full-capture pixel -> crop-image pixel. Calls: nothing. Needs: nothing."""
        sx = self.size_i[0] / self.size_f[0]
        sy = self.size_i[1] / self.size_f[1]
        return (xf - self.origin_f[0]) * sx, (yf - self.origin_f[1]) * sy


def clamp(v: float, lo: float, hi: float) -> float:
    """Limit v to [lo, hi]. Calls: nothing. Needs: nothing."""
    return max(lo, min(hi, v))


def model_to_image(xm: float, ym: float, fmt: str, wi: float, hi: float) -> tuple[float, float]:
    """Model numbers -> model-image pixels for the given coordinate format.

    Calls: nothing. Needs: the format name (norm1000 / norm1 / image_px).
    """
    if fmt == "norm1000":
        return xm / 1000.0 * wi, ym / 1000.0 * hi
    if fmt == "norm1":
        return xm * wi, ym * hi
    if fmt == "image_px":
        return xm, ym
    raise ValueError(f"unknown coord format {fmt!r}")


def image_to_model(xi: float, yi: float, fmt: str, wi: float, hi: float) -> tuple[float, float]:
    """Model-image pixels -> model numbers (inverse of model_to_image).

    Calls: nothing. Needs: the format name.
    """
    if fmt == "norm1000":
        return xi / wi * 1000.0, yi / hi * 1000.0
    if fmt == "norm1":
        return xi / wi, yi / hi
    if fmt == "image_px":
        return xi, yi
    raise ValueError(f"unknown coord format {fmt!r}")


def scale_point(x: float, y: float, src: Size, dst: Size) -> tuple[float, float]:
    """Scale a point from one size to another. Calls: nothing. Needs: nothing."""
    return x * dst.w / src.w, y * dst.h / src.h


def image_to_display(xi: float, yi: float, image: Size, display: Size) -> tuple[float, float]:
    """Model-image pixels -> display points, clamped to the display.

    Calls: scale_point, clamp. Needs: nothing else.
    """
    xd, yd = scale_point(xi, yi, image, display)
    return clamp(xd, 0, display.w), clamp(yd, 0, display.h)


def display_to_image(xd: float, yd: float, image: Size, display: Size) -> tuple[float, float]:
    """Display points -> model-image pixels. Calls: scale_point. Needs: nothing else."""
    return scale_point(xd, yd, display, image)


def full_to_display(xf: float, yf: float, full: Size, display: Size) -> tuple[float, float]:
    """Full-capture pixels -> display points, clamped. Calls: scale_point, clamp. Needs: nothing else."""
    xd, yd = scale_point(xf, yf, full, display)
    return clamp(xd, 0, display.w), clamp(yd, 0, display.h)


def display_to_full(xd: float, yd: float, full: Size, display: Size) -> tuple[float, float]:
    """Display points -> full-capture pixels. Calls: scale_point. Needs: nothing else."""
    return scale_point(xd, yd, display, full)


def display_to_global(xd: float, yd: float, frame_global: tuple[float, float, float, float]) -> tuple[float, float]:
    """Display-local -> global screen points (mirrors the shell's DisplayMap.swift, for tests).

    Calls: nothing. Needs: the display's global frame.
    """
    return frame_global[0] + xd, frame_global[1] + yd


def model_point_to_display(xm: float, ym: float, g: TurnGeometry) -> tuple[float, float]:
    """Model point -> display points for this turn's geometry.

    Calls: model_to_image, clamp, image_to_display. Needs: the TurnGeometry from turn.py.
    """
    xi, yi = model_to_image(xm, ym, g.coord_format, g.image.w, g.image.h)
    xi, yi = clamp(xi, 0, g.image.w), clamp(yi, 0, g.image.h)
    return image_to_display(xi, yi, g.image, g.display)


def normalize_box(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
    """Order corners so (x1, y1) is top-left. Calls: nothing. Needs: nothing."""
    return min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)


def model_box_to_display(box: tuple[float, float, float, float], g: TurnGeometry) -> tuple[float, float, float, float]:
    """Model box -> display box. Calls: model_point_to_display, normalize_box. Needs: TurnGeometry."""
    x1, y1 = model_point_to_display(box[0], box[1], g)
    x2, y2 = model_point_to_display(box[2], box[3], g)
    return normalize_box(x1, y1, x2, y2)


def display_point_to_model(xd: float, yd: float, g: TurnGeometry) -> tuple[float, float]:
    """Display point -> model numbers (used to describe strokes and AX elements to the model).

    Calls: display_to_image, image_to_model. Needs: TurnGeometry.
    """
    xi, yi = display_to_image(xd, yd, g.image, g.display)
    return image_to_model(xi, yi, g.coord_format, g.image.w, g.image.h)


def crop_model_point_to_display(xm: float, ym: float, fmt: str, crop: CropTransform, full: Size, display: Size) -> tuple[float, float]:
    """A point the model gave relative to a crop image -> display points.

    Calls: model_to_image, clamp, CropTransform.to_full, full_to_display.
    Needs: the crop's transform from vision/images.py (zoom refine).
    """
    xc, yc = model_to_image(xm, ym, fmt, crop.size_i[0], crop.size_i[1])
    xc, yc = clamp(xc, 0, crop.size_i[0]), clamp(yc, 0, crop.size_i[1])
    xf, yf = crop.to_full(xc, yc)
    return full_to_display(xf, yf, full, display)


def format_model_number(v: float, fmt: str) -> str:
    """Format a coordinate the way the model writes it (3 decimals for norm1, else integer).

    Calls: nothing. Needs: the format name.
    """
    if fmt == "norm1":
        return f"{v:.3f}"
    return str(int(round(v)))


def coord_spec(fmt: str, wi: int | None = None, hi: int | None = None) -> str:
    """The {COORD_SPEC} sentence for the system prompt, describing the coordinate format.

    Calls: nothing. Needs: the format name (and image size for image_px).
    """
    if fmt == "norm1000":
        return (
            "x and y are integers from 0 to 1000, relative to image 1. "
            "(0,0) is the top-left corner and (1000,1000) is the bottom-right corner."
        )
    if fmt == "image_px":
        size = f"{wi}x{hi}" if wi and hi else "the stated size in"
        return f"x and y are pixel positions in image 1, which is {size} pixels. (0,0) is the top-left corner."
    if fmt == "norm1":
        return (
            "x and y are decimals from 0.0 to 1.0 with three digits, relative to image 1. "
            "(0,0) is the top-left corner."
        )
    raise ValueError(fmt)
