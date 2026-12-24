"""Open 3D scenes: background generation, part lists for L3, focus (BUILD.md 14).

Starts scene generation in the background when a reply contains [SCENE3D:...],
keeps track of which scene is open, saves scenes to <app support>/scenes/<id>.json,
and answers the questions turn.py asks about it (part list for the prompt, part
names, FOCUS3D messages).

Calls: scene3d.generate.generate_scene, protocol (CardShow, SceneShow, SceneFocus),
    Brain.send / Brain.speak, json (scene files), prompt.builder.scene_line.
Needs: the Brain from server.py (models, data folder, send/speak) and the current Turn.
Used by: server.Brain (creates it as brain.scenes), turn.py (start, focus,
    part clicks, open-scene line), home_api.py (reopen from History).
"""

from __future__ import annotations

import asyncio
import json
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
    """Scenes built or loaded this session, and which one is open in the shell.

    Calls: generate_scene, Brain.send/speak. Needs: server.Brain.
    """

    def __init__(self, brain: "Brain") -> None:
        """Start with no scenes open; saved scenes live in <app support>/scenes. Calls: nothing. Needs: the Brain."""
        self.b = brain
        self.dir = brain.root / "scenes"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.scenes: dict[str, dict[str, Any]] = {}
        self.open_id: str | None = None
        self.tasks: dict[str, asyncio.Task] = {}

    def start(self, description: str, turn: "Turn") -> str:
        """Start building a scene in the background and return its new id.

        Calls: asyncio.create_task(_build). Needs: the description from the [SCENE3D] tag.
        """
        scene_id = "sc_" + uuid.uuid4().hex[:8]
        self.tasks[scene_id] = asyncio.create_task(self._build(scene_id, description, turn))
        return scene_id

    async def _build(self, scene_id: str, description: str, turn: "Turn") -> None:
        """Generate, save and show the scene; on failure show a card and say so.

        Calls: Brain.models.engine/sampling("scene3d"), generate_scene,
            json (scenes/<id>.json), Brain.send(SceneShow / CardShow), Brain.speak.
        Needs: a loaded scene3d engine (runtime.ModelManager).
        """
        eng = self.b.models.engine("scene3d")
        if eng is None:
            return
        try:
            scene, info = await generate_scene(eng, description, self.b.models.sampling("scene3d"))
        except (SceneInvalid, Exception) as exc:  # noqa: BLE001
            log.warning("scene generation failed: %s", type(exc).__name__)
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
        (self.dir / f"{scene_id}.json").write_text(json.dumps(scene, indent=1))
        await self.b.send(P.SceneShow(scene_id=scene_id, scene=scene))

    def open_scene(self, scene_id: str | None = None) -> dict | None:
        """Return a scene by id (default: the open one), loading it from disk if needed.

        Calls: json. Needs: scenes saved under scenes/<id>.json.
        """
        sid = scene_id or self.open_id
        if sid is None:
            return None
        if sid not in self.scenes:
            p = self.dir / f"{sid}.json"
            s = json.loads(p.read_text()) if p.exists() else None
            if s:
                self.scenes[sid] = s
        return self.scenes.get(sid)

    def reopen(self, scene_id: str) -> dict | None:
        """Load a saved scene and mark it as open (Home > History "Open 3D model").

        Calls: open_scene. Needs: the scene id from the turn record.
        """
        s = self.open_scene(scene_id)
        if s is not None:
            self.open_id = scene_id
        return s

    def part_name(self, scene_id: str, part_id: str) -> str | None:
        """Human name of a part, used when the user clicks it in the 3D panel.

        Calls: open_scene. Needs: the ids from ui.part_clicked.
        """
        s = self.open_scene(scene_id)
        if not s:
            return None
        return next((p["name"] for p in s["parts"] if p["id"] == part_id), None)

    def open_scene_line(self) -> str:
        """The "[3D model open] title. Parts: ..." line for L3, or "" if none is open.

        Calls: open_scene, prompt.builder.scene_line. Needs: nothing else.
        """
        s = self.open_scene()
        if not s:
            return ""
        from ..prompt.builder import scene_line

        return scene_line(s["title"], [(p["id"], p["name"]) for p in s["parts"]])

    def focus_msg(self, part_id: str) -> P.SceneFocus | None:
        """Build a scene.focus message for a [FOCUS3D:part] tag if the part exists.

        Calls: open_scene, protocol.SceneFocus. Needs: an open scene.
        """
        s = self.open_scene()
        part_id = part_id.strip()
        if s and any(p["id"] == part_id for p in s["parts"]):
            return P.SceneFocus(scene_id=self.open_id, part_id=part_id)
        return None

    def closed(self, scene_id: str) -> None:
        """Forget the open scene when the shell reports ui.scene_closed.

        Calls: nothing. Needs: nothing.
        """
        if self.open_id == scene_id:
            self.open_id = None
