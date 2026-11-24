"""Open 3D scenes: background generation, part lists for L3, focus (BUILD.md 14)."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import TYPE_CHECKING, Any

from .. import protocol as P
from .generate import generate_scene
from .validate import SceneInvalid

if TYPE_CHECKING:
    from ..server import Brain
    from ..turn import Turn

log = logging.getLogger(__name__)


class SceneManager:
    def __init__(self, brain: "Brain") -> None:
        self.b = brain
        self.scenes: dict[str, dict[str, Any]] = {}
        self.open_id: str | None = None
        self.tasks: dict[str, asyncio.Task] = {}

    def start(self, description: str, turn: "Turn") -> str:
        scene_id = "sc_" + uuid.uuid4().hex[:8]
        self.tasks[scene_id] = asyncio.create_task(self._build(scene_id, description, turn))
        return scene_id

    async def _build(self, scene_id: str, description: str, turn: "Turn") -> None:
        eng = self.b.models.engine("scene3d")
        if eng is None:
            return
        try:
            scene, info = await generate_scene(eng, description, self.b.models.sampling("scene3d"))
        except (SceneInvalid, Exception) as exc:  # noqa: BLE001
            log.warning("scene generation failed: %s", exc)
            card_id = "card_" + uuid.uuid4().hex[:8]
            await self.b.send(P.CardShow(turn_id=turn.id, idx=0, card_id=card_id, title="3D model",
                                         body=f"I couldn't build a model of {description[:80]}."))
            await self.b.speak("I couldn't build that model.")
            return
        finally:
            self.tasks.pop(scene_id, None)
        scene["description"] = description
        self.scenes[scene_id] = scene
        self.open_id = scene_id
        self.b.memory.save_scene(scene_id, scene)
        await self.b.send(P.SceneShow(scene_id=scene_id, scene=scene))

    def open_scene(self, scene_id: str | None = None) -> dict | None:
        sid = scene_id or self.open_id
        if sid is None:
            return None
        if sid not in self.scenes:
            s = self.b.memory.load_scene(sid)
            if s:
                self.scenes[sid] = s
        return self.scenes.get(sid)

    def reopen(self, scene_id: str) -> dict | None:
        s = self.open_scene(scene_id)
        if s is not None:
            self.open_id = scene_id
        return s

    def part_name(self, scene_id: str, part_id: str) -> str | None:
        s = self.open_scene(scene_id)
        if not s:
            return None
        return next((p["name"] for p in s["parts"] if p["id"] == part_id), None)

    def open_scene_line(self) -> str:
        s = self.open_scene()
        if not s:
            return ""
        from ..prompt.builder import scene_line

        return scene_line(s["title"], [(p["id"], p["name"]) for p in s["parts"]])

    def focus_msg(self, part_id: str) -> P.SceneFocus | None:
        s = self.open_scene()
        part_id = part_id.strip()
        if s and any(p["id"] == part_id for p in s["parts"]):
            return P.SceneFocus(scene_id=self.open_id, part_id=part_id)
        return None

    def closed(self, scene_id: str) -> None:
        if self.open_id == scene_id:
            self.open_id = None
