"""Shell <-> Brain WebSocket protocol (BUILD.md 6). Source of truth.

Mirrored as Codable structs in shell/Sidekick/Bridge/Messages.swift. Every
message type has a fixture in protocol/fixtures/ decoded by both test suites.
All screen geometry is display-local points, top-left origin, plus display_id.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Msg(BaseModel):
    model_config = ConfigDict(extra="ignore")


# ------------------------------------------------------------------ shared
class DisplayInfo(Msg):
    id: int
    frame_global: list[float]  # [x, y, w, h] in global Quartz points
    scale: float


class Permissions(Msg):
    screen: bool = False
    mic: bool = False
    ax: bool = False
    input_monitoring: bool = False


class FrontApp(Msg):
    bundle_id: str = ""
    name: str = ""
    pid: int = 0


class TurnDisplay(Msg):
    id: int
    size_pt: list[float]  # [w, h]
    scale: float = 2.0


class FocusedElement(Msg):
    role: str = ""
    is_secure: bool = False
    app_bundle_id: str = ""
    caret_rect_pt: list[float] | None = None  # [x, y, w, h] display-local


class ScreenImage(Msg):
    jpeg_b64: str
    w_px: int
    h_px: int


class AXElement(Msg):
    id: int
    role: str = ""
    subrole: str = ""
    title: str = ""
    description: str = ""
    value: str = ""
    help: str = ""
    frame: list[float]  # [x, y, w, h] display-local points
    enabled: bool = True


class Shape(Msg):
    kind: Literal["circle", "arrow", "highlight", "underline", "box", "badge"]
    x: float | None = None
    y: float | None = None
    x1: float | None = None
    y1: float | None = None
    x2: float | None = None
    y2: float | None = None
    n: int | None = None


class Anchor(Msg):
    display_id: int
    x: float
    y: float


# --------------------------------------------------------- shell -> brain
class Hello(Msg):
    type: Literal["hello"] = "hello"
    shell_version: str
    displays: list[DisplayInfo] = []
    permissions: Permissions = Permissions()


class TurnBegin(Msg):
    type: Literal["turn.begin"] = "turn.begin"
    turn_id: str
    mode: Literal["talk", "dictate", "type", "part_click"]
    frontmost_app: FrontApp = FrontApp()
    window_title: str = ""
    display: TurnDisplay
    focused_element: FocusedElement = FocusedElement()


class TurnScreenshot(Msg):
    type: Literal["turn.screenshot"] = "turn.screenshot"
    turn_id: str
    full: ScreenImage


class TurnAXSnapshot(Msg):
    type: Literal["turn.ax_snapshot"] = "turn.ax_snapshot"
    turn_id: str
    elements: list[AXElement] = []


class TurnStroke(Msg):
    type: Literal["turn.stroke"] = "turn.stroke"
    turn_id: str
    points: list[list[float]]  # [x, y, t_ms] display-local
    kind: Literal["point", "circle", "scribble"]
    bbox: list[float]  # [x1, y1, x2, y2]


class TurnText(Msg):
    type: Literal["turn.text"] = "turn.text"
    turn_id: str
    text: str


class TurnEnd(Msg):
    type: Literal["turn.end"] = "turn.end"
    turn_id: str
    reason: Literal["released", "cancelled", "submitted"]


class PartClicked(Msg):
    type: Literal["ui.part_clicked"] = "ui.part_clicked"
    turn_id: str
    scene_id: str
    part_id: str


class SceneClosed(Msg):
    type: Literal["ui.scene_closed"] = "ui.scene_closed"
    scene_id: str


class CardClosed(Msg):
    type: Literal["ui.card_closed"] = "ui.card_closed"
    card_id: str


class Interrupt(Msg):
    type: Literal["interrupt"] = "interrupt"
    reason: Literal["escape", "new_turn"]


class DictationInserted(Msg):
    type: Literal["dictation.inserted"] = "dictation.inserted"
    turn_id: str
    text: str
    method: Literal["ax", "paste"]
    element_ref: str = ""


class DictationEditObserved(Msg):
    type: Literal["dictation.edit_observed"] = "dictation.edit_observed"
    turn_id: str
    inserted: str
    now: str


class InsertResult(Msg):
    type: Literal["insert.result"] = "insert.result"
    turn_id: str
    ok: bool
    method: str = ""
    error: str | None = None


class SettingsChanged(Msg):
    type: Literal["settings.changed"] = "settings.changed"
    key: str
    value: Any


class PermissionResponse(Msg):
    type: Literal["permission.response"] = "permission.response"
    request_id: str
    decision: Literal["once", "always", "deny"]


class CaptureResult(Msg):
    """Phase 6: reply to capture.request (agent screenshot / ax_find tools)."""

    type: Literal["capture.result"] = "capture.result"
    request_id: str
    display: TurnDisplay | None = None
    full: ScreenImage | None = None
    elements: list[AXElement] = []
    frontmost_app: FrontApp = FrontApp()
    window_title: str = ""
    error: str | None = None


class DriveResult(Msg):
    """Phase 6: reply to a drive.* action."""

    type: Literal["drive.result"] = "drive.result"
    request_id: str
    ok: bool
    method: str = ""  # "ax" | "event"
    error: str | None = None


class DriveKilled(Msg):
    """Phase 6: the user took over (Esc, mouse moved, talk chord)."""

    type: Literal["drive.killed"] = "drive.killed"
    reason: str


class JobControl(Msg):
    """Phase 6: status-card buttons (stop, retry, follow-up)."""

    type: Literal["job.control"] = "job.control"
    job_id: str
    action: Literal["stop", "retry", "follow_up"]
    text: str = ""


ShellMessage = Annotated[
    Union[
        Hello, TurnBegin, TurnScreenshot, TurnAXSnapshot, TurnStroke, TurnText, TurnEnd,
        PartClicked, SceneClosed, CardClosed, Interrupt, DictationInserted, DictationEditObserved,
        InsertResult, SettingsChanged, PermissionResponse, CaptureResult, DriveResult, DriveKilled,
        JobControl,
    ],
    Field(discriminator="type"),
]
shell_adapter: TypeAdapter = TypeAdapter(ShellMessage)


def parse_shell_message(data: str | bytes | dict) -> Msg:
    if isinstance(data, dict):
        return shell_adapter.validate_python(data)
    return shell_adapter.validate_json(data)


# --------------------------------------------------------- brain -> shell
class HelloAck(Msg):
    type: Literal["hello.ack"] = "hello.ack"
    brain_version: str
    profile: str
    models_loaded: list[str] = []
    engine: str = ""


class Status(Msg):
    type: Literal["status"] = "status"
    state: Literal["idle", "listening", "thinking", "speaking", "loading", "error"]
    detail: str | None = None


class SttPartial(Msg):
    type: Literal["stt.partial"] = "stt.partial"
    turn_id: str
    text: str


class SttFinal(Msg):
    type: Literal["stt.final"] = "stt.final"
    turn_id: str
    text: str


class AssistantSentence(Msg):
    type: Literal["assistant.sentence"] = "assistant.sentence"
    turn_id: str
    idx: int
    text: str


class SpeechSentenceStart(Msg):
    type: Literal["speech.sentence_start"] = "speech.sentence_start"
    turn_id: str
    idx: int


class SpeechDone(Msg):
    type: Literal["speech.done"] = "speech.done"
    turn_id: str


class OverlayPoint(Msg):
    type: Literal["overlay.point"] = "overlay.point"
    turn_id: str
    idx: int
    display_id: int
    x: float
    y: float
    label: str = ""
    snapped: bool = False


class OverlayDraw(Msg):
    type: Literal["overlay.draw"] = "overlay.draw"
    turn_id: str
    idx: int
    display_id: int
    shape: Shape
    label: str | None = None


class OverlayClear(Msg):
    type: Literal["overlay.clear"] = "overlay.clear"
    turn_id: str | None = None


class CardShow(Msg):
    type: Literal["card.show"] = "card.show"
    turn_id: str
    idx: int
    card_id: str
    title: str
    body: str
    anchor: Anchor | None = None
    kind: Literal["note", "job", "result"] = "note"


class SceneShow(Msg):
    type: Literal["scene.show"] = "scene.show"
    scene_id: str
    scene: dict[str, Any]


class SceneFocus(Msg):
    type: Literal["scene.focus"] = "scene.focus"
    scene_id: str
    part_id: str


class InsertText(Msg):
    type: Literal["insert.text"] = "insert.text"
    turn_id: str
    text: str
    purpose: Literal["dictation", "draft"]
    allow_newlines: bool = False


class ErrorMsg(Msg):
    type: Literal["error"] = "error"
    code: str
    message: str
    turn_id: str | None = None


class PermissionRequest(Msg):
    type: Literal["permission.request"] = "permission.request"
    request_id: str
    title: str
    detail: str
    allow_always: bool = True


class PermissionDismiss(Msg):
    type: Literal["permission.dismiss"] = "permission.dismiss"
    request_id: str


class CaptureRequest(Msg):
    """Phase 6: ask the shell for a fresh screenshot + AX snapshot."""

    type: Literal["capture.request"] = "capture.request"
    request_id: str
    want_image: bool = True


class DriveAction(Msg):
    """Phase 6: one computer-control action. The buddy cursor leads it."""

    type: Literal["drive.action"] = "drive.action"
    request_id: str
    action: Literal["click", "press", "set_value", "type_text", "key", "scroll", "move"]
    display_id: int | None = None
    x: float | None = None
    y: float | None = None
    ax_id: int | None = None
    text: str | None = None
    combo: str | None = None
    dx: float | None = None
    dy: float | None = None


class DriveSessionMsg(Msg):
    """Phase 6: drive mode on/off (arms the kill switch)."""

    type: Literal["drive.session"] = "drive.session"
    active: bool
    job_id: str = ""


class JobUpdate(Msg):
    """Phase 6: status card for an agent job."""

    type: Literal["job.update"] = "job.update"
    job_id: str
    title: str
    state: Literal["queued", "running", "waiting", "done", "failed", "stopped"]
    steps: list[str] = []
    result: str | None = None


class HomeURL(Msg):
    """Phase 5: where the Home window loads its UI from (served by the brain)."""

    type: Literal["home.url"] = "home.url"
    url: str


class Speak(Msg):
    """Short spoken line outside a turn (job results, drive stop)."""

    type: Literal["speak"] = "speak"
    text: str


class SettingsUpdate(Msg):
    """Settings the shell applies itself (hotkeys, captions, debug red dot)."""

    type: Literal["settings.update"] = "settings.update"
    values: dict[str, Any]


BrainMessage = Annotated[
    Union[
        HelloAck, Status, SttPartial, SttFinal, AssistantSentence, SpeechSentenceStart, SpeechDone,
        OverlayPoint, OverlayDraw, OverlayClear, CardShow, SceneShow, SceneFocus, InsertText, ErrorMsg,
        PermissionRequest, PermissionDismiss, CaptureRequest, DriveAction, DriveSessionMsg, JobUpdate,
        HomeURL, Speak, SettingsUpdate,
    ],
    Field(discriminator="type"),
]
brain_adapter: TypeAdapter = TypeAdapter(BrainMessage)


def parse_brain_message(data: str | bytes | dict) -> Msg:
    if isinstance(data, dict):
        return brain_adapter.validate_python(data)
    return brain_adapter.validate_json(data)


def _types(union) -> list[str]:
    import typing

    inner = typing.get_args(union)[0]  # Union[...] inside Annotated
    return [m.model_fields["type"].default for m in typing.get_args(inner)]


SHELL_TYPES = _types(ShellMessage)
BRAIN_TYPES = _types(BrainMessage)
