"""Validate and normalize 3D scene JSON (BUILD.md 14.3). Pure.

Checks: 4 to 60 parts, unique snake_case ids, known shapes, finite numbers,
sizes > 0, at most 64 points per lathe/extrude/tube. Cosmetic issues are
repaired locally (long descriptions are trimmed to 25 words, annotations that
point at missing parts are dropped). The scene is scaled and centered to fit a
10-unit cube, and its bounding box is returned for the camera fit.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
MATERIALS = ("metal", "plastic", "glass", "rubber", "organic", "stone", "wood", "emissive")
MAX_POINTS = 64
FIT = 10.0


class SceneInvalid(Exception):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def _finite(v: float) -> float:
    if not math.isfinite(v):
        raise ValueError("number must be finite")
    return v


def _pos(v: float) -> float:
    _finite(v)
    if v <= 0:
        raise ValueError("size must be > 0")
    return v


class _S(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Box(_S):
    type: Literal["box"]
    width: float
    height: float
    depth: float
    @field_validator("width", "height", "depth")
    @classmethod
    def check_positive(cls, v: float) -> float:
        return _pos(v)


class Sphere(_S):
    type: Literal["sphere"]
    radius: float
    @field_validator("radius")
    @classmethod
    def check_positive(cls, v: float) -> float:
        return _pos(v)


class Cylinder(_S):
    type: Literal["cylinder"]
    radiusTop: float
    radiusBottom: float
    height: float

    @field_validator("radiusTop", "radiusBottom")
    @classmethod
    def _r(cls, v: float) -> float:
        _finite(v)
        if v < 0:
            raise ValueError("radius must be >= 0")
        return v

    @field_validator("height")
    @classmethod
    def check_positive(cls, v: float) -> float:
        return _pos(v)


class Cone(_S):
    type: Literal["cone"]
    radius: float
    height: float
    @field_validator("radius", "height")
    @classmethod
    def check_positive(cls, v: float) -> float:
        return _pos(v)


class Torus(_S):
    type: Literal["torus"]
    radius: float
    tube: float
    @field_validator("radius", "tube")
    @classmethod
    def check_positive(cls, v: float) -> float:
        return _pos(v)


class Capsule(_S):
    type: Literal["capsule"]
    radius: float
    length: float
    @field_validator("radius", "length")
    @classmethod
    def check_positive(cls, v: float) -> float:
        return _pos(v)


def _check_points(pts: list[list[float]], dims: int, min_n: int) -> list[list[float]]:
    if len(pts) > MAX_POINTS:
        raise ValueError(f"at most {MAX_POINTS} points")
    if len(pts) < min_n:
        raise ValueError(f"at least {min_n} points")
    for p in pts:
        if len(p) != dims:
            raise ValueError(f"each point needs {dims} numbers")
        for v in p:
            _finite(v)
    return pts


class Lathe(_S):
    type: Literal["lathe"]
    points: list[list[float]]

    @field_validator("points")
    @classmethod
    def _p(cls, v):
        _check_points(v, 2, 2)
        if any(p[0] < 0 for p in v):
            raise ValueError("lathe radius must be >= 0")
        return v


class Extrude(_S):
    type: Literal["extrude"]
    points: list[list[float]]
    depth: float

    @field_validator("points")
    @classmethod
    def _p(cls, v):
        return _check_points(v, 2, 3)

    @field_validator("depth")
    @classmethod
    def check_positive(cls, v: float) -> float:
        return _pos(v)


class Tube(_S):
    type: Literal["tube"]
    path: list[list[float]]
    radius: float

    @field_validator("path")
    @classmethod
    def _p(cls, v):
        return _check_points(v, 3, 2)

    @field_validator("radius")
    @classmethod
    def check_positive(cls, v: float) -> float:
        return _pos(v)


Shape = Union[Box, Sphere, Cylinder, Cone, Torus, Capsule, Lathe, Extrude, Tube]


class Part(_S):
    id: str
    name: str
    description: str = ""
    group: str = ""
    shape: Shape = Field(discriminator="type")
    position: list[float] = [0.0, 0.0, 0.0]
    rotation: list[float] = [0.0, 0.0, 0.0]
    color: str = "#9aa0a6"
    material: str = "plastic"

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"id {v!r} must be snake_case")
        return v

    @field_validator("position", "rotation")
    @classmethod
    def _v3(cls, v: list[float]) -> list[float]:
        if len(v) != 3:
            raise ValueError("needs 3 numbers")
        for x in v:
            _finite(x)
        return v

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        if not re.match(r"^#[0-9a-fA-F]{6}$", v):
            return "#9aa0a6"
        return v

    @field_validator("material")
    @classmethod
    def _mat(cls, v: str) -> str:
        return v if v in MATERIALS else "plastic"


class Annotation(_S):
    partId: str
    text: str


class Scene(_S):
    title: str
    up: str = "y"
    parts: list[Part]
    annotations: list[Annotation] = []


@dataclass
class BBox:
    min: tuple[float, float, float]
    max: tuple[float, float, float]

    @property
    def center(self) -> tuple[float, float, float]:
        return tuple((a + b) / 2 for a, b in zip(self.min, self.max))  # type: ignore[return-value]

    @property
    def size(self) -> tuple[float, float, float]:
        return tuple(b - a for a, b in zip(self.min, self.max))  # type: ignore[return-value]


def _local_extent(s) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    t = s.type
    if t == "box":
        return (-s.width / 2, -s.height / 2, -s.depth / 2), (s.width / 2, s.height / 2, s.depth / 2)
    if t == "sphere":
        return (-s.radius,) * 3, (s.radius,) * 3
    if t == "cylinder":
        r = max(s.radiusTop, s.radiusBottom)
        return (-r, -s.height / 2, -r), (r, s.height / 2, r)
    if t == "cone":
        return (-s.radius, -s.height / 2, -s.radius), (s.radius, s.height / 2, s.radius)
    if t == "torus":
        R = s.radius + s.tube
        return (-R, -R, -s.tube), (R, R, s.tube)
    if t == "capsule":
        h = s.length / 2 + s.radius
        return (-s.radius, -h, -s.radius), (s.radius, h, s.radius)
    if t == "lathe":
        r = max(p[0] for p in s.points)
        ys = [p[1] for p in s.points]
        return (-r, min(ys), -r), (r, max(ys), r)
    if t == "extrude":
        xs = [p[0] for p in s.points]
        ys = [p[1] for p in s.points]
        return (min(xs), min(ys), 0.0), (max(xs), max(ys), s.depth)
    if t == "tube":
        xs, ys, zs = zip(*s.path)
        r = s.radius
        return (min(xs) - r, min(ys) - r, min(zs) - r), (max(xs) + r, max(ys) + r, max(zs) + r)
    raise ValueError(t)


def _rotate(p, rot_deg):
    rx, ry, rz = (math.radians(a) for a in rot_deg)
    x, y, z = p
    # Three.js Euler order XYZ: R = Rx * Ry * Rz applied to the vector
    cz, sz = math.cos(rz), math.sin(rz)
    x, y = x * cz - y * sz, x * sz + y * cz
    cy, sy = math.cos(ry), math.sin(ry)
    x, z = x * cy + z * sy, -x * sy + z * cy
    cx, sx = math.cos(rx), math.sin(rx)
    y, z = y * cx - z * sx, y * sx + z * cx
    return x, y, z


def part_bbox(p: Part) -> BBox:
    lo, hi = _local_extent(p.shape)
    corners = [(a, b, c) for a in (lo[0], hi[0]) for b in (lo[1], hi[1]) for c in (lo[2], hi[2])]
    pts = [tuple(v + o for v, o in zip(_rotate(c, p.rotation), p.position)) for c in corners]
    xs, ys, zs = zip(*pts)
    return BBox((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))


def scene_bbox(parts: list[Part]) -> BBox:
    boxes = [part_bbox(p) for p in parts]
    mn = tuple(min(b.min[i] for b in boxes) for i in range(3))
    mx = tuple(max(b.max[i] for b in boxes) for i in range(3))
    return BBox(mn, mx)  # type: ignore[arg-type]


def _scale_shape(s: dict, k: float) -> dict:
    out = dict(s)
    for key in ("width", "height", "depth", "radius", "radiusTop", "radiusBottom", "tube", "length"):
        if key in out:
            out[key] = out[key] * k
    if "points" in out:
        out["points"] = [[v * k for v in p] for p in out["points"]]
    if "path" in out:
        out["path"] = [[v * k for v in p] for p in out["path"]]
    return out


def _trim_words(text: str, n: int = 25) -> str:
    w = text.split()
    return " ".join(w[:n]) + ("" if len(w) <= n else ".")


def _decimate(points: list, limit: int = MAX_POINTS) -> list:
    """Evenly keep at most `limit` points, always keeping the first and last."""
    if len(points) <= limit:
        return points
    step = (len(points) - 1) / (limit - 1)
    return [points[round(i * step)] for i in range(limit)]


def _local_repairs(data: dict) -> dict:
    """Cheap fixes that do not need the model: over-long point lists are decimated."""
    for p in data.get("parts", []) if isinstance(data.get("parts"), list) else []:
        shape = p.get("shape") if isinstance(p, dict) else None
        if isinstance(shape, dict):
            for key in ("points", "path"):
                if isinstance(shape.get(key), list) and len(shape[key]) > MAX_POINTS:
                    shape[key] = _decimate(shape[key])
    return data


def validate_scene(data: Any) -> tuple[dict, BBox]:
    """Return (normalized scene dict, bbox after normalization) or raise SceneInvalid."""
    if not isinstance(data, dict):
        raise SceneInvalid(["top level must be a JSON object"])
    data = _local_repairs(data)
    errors: list[str] = []
    try:
        scene = Scene.model_validate(data)
    except ValidationError as exc:
        for e in exc.errors()[:15]:
            loc = ".".join(str(x) for x in e["loc"])
            errors.append(f"{loc}: {e['msg']}")
        raise SceneInvalid(errors) from None
    n = len(scene.parts)
    if n < 4 or n > 60:
        errors.append(f"scene has {n} parts; it needs 4 to 60")
    ids = [p.id for p in scene.parts]
    dups = sorted({i for i in ids if ids.count(i) > 1})
    if dups:
        errors.append(f"duplicate part ids: {', '.join(dups)}")
    if errors:
        raise SceneInvalid(errors)
    idset = set(ids)
    annotations = [a.model_dump() for a in scene.annotations if a.partId in idset]
    bb = scene_bbox(scene.parts)
    extent = max(bb.size) or 1.0
    k = FIT / extent
    c = bb.center
    parts = []
    for p in scene.parts:
        d = p.model_dump()
        d["description"] = _trim_words(d["description"])
        d["position"] = [(v - ci) * k for v, ci in zip(p.position, c)]
        d["shape"] = _scale_shape(d["shape"], k)
        parts.append(d)
    out = {"title": scene.title, "up": "y", "parts": parts, "annotations": annotations}
    nb = BBox(tuple((a - ci) * k for a, ci in zip(bb.min, c)), tuple((b - ci) * k for b, ci in zip(bb.max, c)))  # type: ignore[arg-type]
    out["bbox"] = {"min": list(nb.min), "max": list(nb.max)}
    return out, nb
