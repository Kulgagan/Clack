"""Shell <-> Brain WebSocket protocol (BUILD.md 6). Source of truth.

Mirrored as Codable structs in shell/Clack/Core/Messages.swift. Every
message type has a fixture in protocol/fixtures/ decoded by both test suites.
All screen geometry is display-local points, top-left origin, plus display_id.

Each class below is one JSON message (its `type` field picks the class) or a
shared nested object. Messages have no behavior; each docstring names who sends
it and who handles it.

Calls: pydantic only.
Needs: nothing from other Clack files.
Used by: server.py (parse_shell_message, Brain.send), turn.py, dictation/flow.py,
    scene3d/manager.py, actions.py, home_api.py (build messages);
    protocol/gen_fixtures.py (writes the fixtures); tests.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Msg(BaseModel):
    """Base for every message and nested object; unknown fields are ignored.

    Calls: pydantic. Needs: nothing.
    """

    model_config = ConfigDict(extra="ignore")


# ------------------------------------------------------------------ shared
class DisplayInfo(Msg):
    """A connected display: id, global frame in Quartz points, backing scale. Sent inside hello."""

    id: int
    frame_global: list[float]  # [x, y, w, h] in global Quartz points
    scale: float


class Permissions(Msg):
    """Which macOS permissions the shell has (Screen Recording, Microphone, Accessibility, Input Monitoring)."""

    screen: bool = False
    mic: bool = False
    ax: bool = False
    input_monitoring: bool = False


class FrontApp(Msg):
    """The frontmost app: bundle id, name, process id. From the shell's NSWorkspace."""

    bundle_id: str = ""
    name: str = ""
    pid: int = 0


class TurnDisplay(Msg):
    """The display a turn's screenshot was taken on: id, size in points, scale."""

    id: int
    size_pt: list[float]  # [w, h]
    scale: float = 2.0


class FocusedElement(Msg):
    """The focused text element at turn start (secure fields refuse dictation; caret places the bubble).

    From shell/Clack/AX/FocusedElement.swift.
    """

    role: str = ""
    is_secure: bool = False
    app_bundle_id: str = ""
    caret_rect_pt: list[float] | None = None  # [x, y, w, h] display-local


class ScreenImage(Msg):
    """A base64 JPEG screenshot at native resolution. From shell/Clack/Capture/ScreenCapture.swift."""

    jpeg_b64: str
    w_px: int
    h_px: int


class AXElement(Msg):
    """One Accessibility element (role, text, frame in display points). From shell/Clack/AX/AXSnapshot.swift.

    Used by vision/snap.py for snapping and by the act loop (screen_context.py).
    """

    id: int
    role: str = ""
    subrole: str = ""
    title: str = ""
    description: str = ""
    value: str = ""
    help: str = ""
    frame: list[float]  # [x, y, w, h] display-local points
    enabled: bool = True
    hint: str = ""  # a name for a control that has none: its label beside it, placeholder or identifier ("new note")
    area: int = 0  # which of ActionResult.areas it is in (1 is the first), 0: none
    row: int = 0  # things with the same number are one row, card or list entry; 0: none


class ScreenArea(Msg):
    """A part of the front window. dialog: in front of everything else, which cannot be used until it is closed. menu, popover:
    open on top. main, sidebar, toolbar, footer: from the app's own structure or a web page's landmarks. Sent inside action.result."""

    kind: Literal["dialog", "menu", "popover", "main", "sidebar", "toolbar", "footer"]
    name: str = ""
    frame: list[float]


class Shape(Msg):
    """A drawing for overlay.draw, in display points: an arrow to (x, y), or a circle, highlight or
    underline of the box (x1, y1, x2, y2)."""

    kind: Literal["circle", "arrow", "highlight", "underline"]
    x: float | None = None
    y: float | None = None
    x1: float | None = None
    y1: float | None = None
    x2: float | None = None
    y2: float | None = None


class Anchor(Msg):
    """Where to place a card (display id and point)."""

    display_id: int
    x: float
    y: float


# --------------------------------------------------------- shell -> brain
class Hello(Msg):
    """Shell -> brain on connect: shell version, displays, permissions. Handled by Brain.handle."""

    type: Literal["hello"] = "hello"
    shell_version: str
    displays: list[DisplayInfo] = []
    permissions: Permissions = Permissions()


class TurnBegin(Msg):
    """Shell -> brain when a chord goes down (or a typed box / part click opens a turn).

    Handled by TurnOrchestrator.on_turn_begin (turn.py).
    """

    type: Literal["turn.begin"] = "turn.begin"
    turn_id: str
    mode: Literal["talk", "dictate", "type", "part_click"]
    frontmost_app: FrontApp = FrontApp()
    window_title: str = ""
    display: TurnDisplay
    focused_element: FocusedElement = FocusedElement()


class TurnScreenshot(Msg):
    """Shell -> brain: the screenshot for a turn. Handled by TurnOrchestrator.on_screenshot."""

    type: Literal["turn.screenshot"] = "turn.screenshot"
    turn_id: str
    full: ScreenImage


class TurnAXSnapshot(Msg):
    """Shell -> brain: Accessibility elements of the focused window. Handled by TurnOrchestrator.on_ax_snapshot."""

    type: Literal["turn.ax_snapshot"] = "turn.ax_snapshot"
    turn_id: str
    elements: list[AXElement] = []


class ScreenTextItem(Msg):
    """One line of text read off the screenshot: the text and its frame in display points."""

    text: str
    frame: list[float]  # x, y, w, h display points


class TurnScreenText(Msg):
    """Shell -> brain: the text on the turn's screenshot (Vision OCR in shell/Clack/Capture/ScreenText.swift),
    so points can snap to the words on diagrams, PDFs and images that have no Accessibility elements.
    Handled by TurnOrchestrator.on_screen_text."""

    type: Literal["turn.screen_text"] = "turn.screen_text"
    turn_id: str
    items: list[ScreenTextItem] = []


class TurnStroke(Msg):
    """Shell -> brain: a classified mouse stroke made while talking. Handled by TurnOrchestrator.on_stroke."""

    type: Literal["turn.stroke"] = "turn.stroke"
    turn_id: str
    points: list[list[float]]  # [x, y, t_ms] display-local
    kind: Literal["point", "circle", "scribble"]
    bbox: list[float]  # [x1, y1, x2, y2]


class TurnText(Msg):
    """Shell -> brain: the text of a typed question. Handled by TurnOrchestrator.on_text."""

    type: Literal["turn.text"] = "turn.text"
    turn_id: str
    text: str


class TurnEnd(Msg):
    """Shell -> brain: chord released, cancelled or typed text submitted. Handled by TurnOrchestrator.on_turn_end."""

    type: Literal["turn.end"] = "turn.end"
    turn_id: str
    reason: Literal["released", "cancelled", "submitted"]


class PartClicked(Msg):
    """Shell -> brain: a 3D part was clicked. Handled by TurnOrchestrator.on_part_clicked."""

    type: Literal["ui.part_clicked"] = "ui.part_clicked"
    turn_id: str
    scene_id: str
    part_id: str


class SceneClosed(Msg):
    """Shell -> brain: the 3D panel was closed. Handled by SceneManager.closed."""

    type: Literal["ui.scene_closed"] = "ui.scene_closed"
    scene_id: str


class CardClosed(Msg):
    """Shell -> brain: a card was closed. Handled by Brain.handle."""

    type: Literal["ui.card_closed"] = "ui.card_closed"
    card_id: str


class Interrupt(Msg):
    """Shell -> brain: Esc or a new chord while speaking. Handled by TurnOrchestrator.interrupt."""

    type: Literal["interrupt"] = "interrupt"
    reason: Literal["escape", "new_turn"]


class DictationEditObserved(Msg):
    """Shell -> brain: the user edited inserted text (from EditWatcher.swift). Handled by DictationFlow.edit_observed."""

    type: Literal["dictation.edit_observed"] = "dictation.edit_observed"
    turn_id: str
    inserted: str
    now: str


class InsertResult(Msg):
    """Shell -> brain: outcome of a draft insert.text. Logged by Brain.handle."""

    type: Literal["insert.result"] = "insert.result"
    turn_id: str
    ok: bool
    method: str = ""
    error: str | None = None


class SettingsChanged(Msg):
    """Shell -> brain: a setting changed in the shell (e.g. menu bar). Handled by Brain.change_setting."""

    type: Literal["settings.changed"] = "settings.changed"
    key: str
    value: Any


class PermissionResponse(Msg):
    """Shell -> brain: the user's answer to a permission prompt (always: for this task). Resolved by actions.ShellRequests."""

    type: Literal["permission.response"] = "permission.response"
    request_id: str
    decision: Literal["once", "always", "deny"]


class DataItem(Msg):
    """One calendar event or reminder read on the Mac (EventKit, shell/Clack/Control/QuickActions.swift).
    Times are local, "YYYY-MM-DDTHH:MM"; empty when there is none (a reminder without a due date)."""

    title: str
    start: str = ""  # event start, or a reminder's due date
    end: str = ""
    all_day: bool = False
    source: str = ""  # the calendar or reminder list
    location: str = ""


class FocusInfo(Msg):
    """The element that would receive typing now (secure: a password field). Sent inside action.result."""

    role: str = ""
    secure: bool = False
    frame: list[float] | None = None
    value: str = ""


class ActionResult(Msg):
    """Reply to action.request: the calendar or reminder items, or, after opening an app, what is on
    screen now (Accessibility elements and the text read off a fresh screenshot; no image).

    Shell -> brain. Handled by actions.ShellRequests (resolves the waiting request).
    error: "access_denied" when Calendars or Reminders access is off, "not_found" for an unknown app.
    """

    type: Literal["action.result"] = "action.result"
    request_id: str
    ok: bool = True
    items: list[DataItem] = []
    app: FrontApp = FrontApp()
    window_title: str = ""
    elements: list[AXElement] = []
    screen_text: list[ScreenTextItem] = []
    error: str | None = None
    display_id: int | None = None  # the display all of this is on (the front window's)
    window_frame: list[float] | None = None  # [x, y, w, h] of the front window
    menus: list[str] = []  # the app's menu commands: "File > New Window (cmd+n)"
    focused: FocusInfo | None = None
    read_ms: int | None = None
    below: list[str] = []  # what comes further down, out of sight: 'button "Send"'
    moved: list[list[float]] = []  # where the picture changed since the last look: up to 4 boxes [x, y, w, h]
    image: ScreenImage | None = None  # the front window, at most 832 px, when asked for (with_image)
    image_frame: list[float] | None = None  # what it covers: [x, y, w, h] in display points
    # How the action asked about (ActionRequest.after) went. confirmed: the expected effect is there. changed: something
    # reacted and came to rest, not the expected effect if one was named. loading: still loading after the full wait.
    # nothing: no reaction in the full wait. "": not after an action.
    outcome: Literal["", "confirmed", "changed", "loading", "nothing"] = ""
    waited_ms: int | None = None
    signs: list[str] = []  # what reacted: value, focus, title, window, menu, layout, app, picture, target
    cut: Literal["", "count", "time", "depth", "no answer"] = ""  # the elements are not all of them, and why
    areas: list[ScreenArea] = []  # the parts of the window (AXElement.area)


class DriveResult(Msg):
    """The outcome of a drive.action; error says why nothing was done. "changed": the window, the focus or the target is
    not as it was at the brain's last look, so it was not done (DriveAction.force does it anyway).

    Shell -> brain (from DriveSession.swift). Resolved by actions.ShellRequests.
    """

    type: Literal["drive.result"] = "drive.result"
    request_id: str
    ok: bool
    method: str = ""  # "ax" | "event"
    error: str | None = None


class SystemEvent(Msg):
    """Something happened to the Mac that Clack has to know about. sleep, wake; away, back: another user's screen (fast user
    switching); audio_output: sound goes to another device now; memory_low: macOS is short of memory.

    Shell -> brain (from App/SystemWatcher.swift). Handled by Brain.on_system_event.
    """

    type: Literal["system.event"] = "system.event"
    kind: Literal["sleep", "wake", "away", "back", "audio_output", "memory_low"]


class DirectUndo(Msg):
    """How to take a direct action back: another direct.request, kept by the brain for "undo that". Sent inside direct.result."""

    op: str
    args: dict[str, Any] = {}


class DirectResult(Msg):
    """The outcome of a direct.request: `data` is what was read back afterwards, never what was asked for.

    Shell -> brain (from Control/DirectActions.swift). Resolved by actions.ShellRequests.
    error: "access_denied" (data.what says to what), "not_found", "ambiguous" (choices has the names), "exists", "nothing_playing",
    "unsaved" (the app is asking about unsaved changes), "not_supported" (no direct way here: use the screen), or a sentence.
    """

    type: Literal["direct.result"] = "direct.result"
    request_id: str
    ok: bool
    error: str | None = None
    data: dict[str, Any] = {}
    choices: list[str] = []
    undo: DirectUndo | None = None


class DriveKilled(Msg):
    """The user took over (Esc, mouse moved, talk chord).

    Shell -> brain. Handled by TurnOrchestrator.on_drive_killed (stops the reply).
    """

    type: Literal["drive.killed"] = "drive.killed"
    reason: str


ShellMessage = Annotated[
    Union[
        Hello, TurnBegin, TurnScreenshot, TurnAXSnapshot, TurnScreenText, TurnStroke, TurnText, TurnEnd,
        PartClicked, SceneClosed, CardClosed, Interrupt, DictationEditObserved,
        InsertResult, SettingsChanged, PermissionResponse, DriveResult, DriveKilled,
        ActionResult, DirectResult, SystemEvent,
    ],
    Field(discriminator="type"),
]
shell_adapter: TypeAdapter = TypeAdapter(ShellMessage)


def parse_shell_message(data: str | bytes | dict) -> Msg:
    """Parse a shell -> brain message (JSON text or dict) into its class by `type`.

    Calls: pydantic TypeAdapter. Needs: nothing; raises ValidationError on bad input.
    """
    if isinstance(data, dict):
        return shell_adapter.validate_python(data)
    return shell_adapter.validate_json(data)


# --------------------------------------------------------- brain -> shell
class HelloAck(Msg):
    """Brain -> shell: reply to hello with version, profile, loaded models and engine name."""

    type: Literal["hello.ack"] = "hello.ack"
    brain_version: str
    profile: str
    models_loaded: list[str] = []
    engine: str = ""


class Status(Msg):
    """Brain -> shell: overall state for the menu bar and buddy cursor (idle, listening, thinking, ...)."""

    type: Literal["status"] = "status"
    state: Literal["idle", "listening", "thinking", "speaking", "loading", "error"]
    detail: str | None = None


class SttPartial(Msg):
    """Brain -> shell: live partial transcript (dictation bubble, captions)."""

    type: Literal["stt.partial"] = "stt.partial"
    turn_id: str
    text: str


class SttFinal(Msg):
    """Brain -> shell: final transcript of the turn."""

    type: Literal["stt.final"] = "stt.final"
    turn_id: str
    text: str


class AssistantSentence(Msg):
    """Brain -> shell: text of reply sentence idx (shown as a caption when it starts)."""

    type: Literal["assistant.sentence"] = "assistant.sentence"
    turn_id: str
    idx: int
    text: str


class SpeechSentenceStart(Msg):
    """Brain -> shell: sentence idx started playing; the shell then shows overlays tagged with idx.

    word_ms: when each word of the sentence's caption starts (ms after this message), from Kokoro's
    timings; duration_ms: how long the sentence's audio lasts. The shell pages long captions and
    lights words as they are said with them. Both are absent when there is no voice (captions only).
    """

    type: Literal["speech.sentence_start"] = "speech.sentence_start"
    turn_id: str
    idx: int
    word_ms: list[int] | None = None
    duration_ms: int | None = None


class SpeechDone(Msg):
    """Brain -> shell: the reply finished speaking (drawings clear 1.5 s later)."""

    type: Literal["speech.done"] = "speech.done"
    turn_id: str


class OverlayPoint(Msg):
    """Brain -> shell: fly the buddy cursor to a point (display points) when sentence idx starts."""

    type: Literal["overlay.point"] = "overlay.point"
    turn_id: str
    idx: int
    display_id: int
    x: float
    y: float
    label: str = ""
    snapped: bool = False


class OverlayDraw(Msg):
    """Brain -> shell: draw a shape (rough.js overlay) when sentence idx starts."""

    type: Literal["overlay.draw"] = "overlay.draw"
    turn_id: str
    idx: int
    display_id: int
    shape: Shape
    label: str | None = None


class OverlayClear(Msg):
    """Brain -> shell: remove drawings (for one turn, or all)."""

    type: Literal["overlay.clear"] = "overlay.clear"
    turn_id: str | None = None


class CardShow(Msg):
    """Brain -> shell: show a note / result card."""

    type: Literal["card.show"] = "card.show"
    turn_id: str
    idx: int
    card_id: str
    title: str
    body: str
    anchor: Anchor | None = None
    kind: Literal["note", "result"] = "note"


class SceneShow(Msg):
    """Brain -> shell: open the 3D panel with a validated scene (scene3d/validate.py output)."""

    type: Literal["scene.show"] = "scene.show"
    scene_id: str
    scene: dict[str, Any]


class SceneFocus(Msg):
    """Brain -> shell: highlight a part and move the camera to it ([FOCUS3D])."""

    type: Literal["scene.focus"] = "scene.focus"
    scene_id: str
    part_id: str


class DiagramBox(Msg):
    """One placed box of a diagram, in diagram pixels (top-left x, y), with its text already wrapped."""

    id: str
    label: str
    note: str = ""
    x: float
    y: float
    w: float
    h: float
    name_lines: list[str] = []
    note_lines: list[str] = []
    kind: Literal["process", "decision", "terminal", "data"] = "process"  # the shape ([MAP] only)


class DiagramLane(Msg):
    """A process map's lane: its name and the band it fills (top y and height, the full width)."""

    label: str
    y: float
    h: float


class DiagramRoute(Msg):
    """One connection: an SVG path between box edges, its kind and where its label sits."""

    src: str
    dst: str
    label: str = ""
    kind: Literal["arrow", "line", "both"] = "arrow"
    path: str
    lx: float
    ly: float


class DiagramShow(Msg):
    """Brain -> shell: open the diagram panel with a laid-out flowchart ([DIAGRAM] tag, diagram/layout.py),
    when sentence idx starts."""

    type: Literal["diagram.show"] = "diagram.show"
    turn_id: str
    idx: int
    diagram_id: str
    title: str = ""
    width: float
    height: float
    shape: str = "rows"  # ring | snake | rows | columns ([DIAGRAM]); lanes | flow ([MAP], diagram/map_layout.py)
    boxes: list[DiagramBox]
    routes: list[DiagramRoute] = []
    lanes: list[DiagramLane] = []
    header: float = 0  # width of the lane names' column on the left


class DiagramFocus(Msg):
    """Brain -> shell: highlight a box of the open diagram and move the buddy to it ([FOCUS]), when
    sentence idx starts."""

    type: Literal["diagram.focus"] = "diagram.focus"
    turn_id: str
    idx: int
    diagram_id: str
    node_id: str


class InsertText(Msg):
    """Brain -> shell: type text into the focused field (dictation or a [TYPE] draft)."""

    type: Literal["insert.text"] = "insert.text"
    turn_id: str
    text: str
    purpose: Literal["dictation", "draft"]
    allow_newlines: bool = False


class ErrorMsg(Msg):
    """Brain -> shell: an error to show as a toast / red buddy."""

    type: Literal["error"] = "error"
    code: str
    message: str
    turn_id: str | None = None


class PermissionRequest(Msg):
    """Brain -> shell: ask before something that cannot be undone (guard.py): Allow / Allow for this task / Don't."""

    type: Literal["permission.request"] = "permission.request"
    request_id: str
    title: str
    detail: str
    allow_always: bool = True


class PermissionDismiss(Msg):
    """Brain -> shell: close a permission prompt (stopped, or nobody answered)."""

    type: Literal["permission.dismiss"] = "permission.dismiss"
    request_id: str


class DriveAction(Msg):
    """One thing to do on the Mac. The buddy cursor leads it, and the shell checks the target again right before.

    Brain -> shell (DriveSession.swift); answered with drive.result.
    x, y, ax_id, role, label: the target as the brain saw it (ax_id absent: a line of text read off the screen,
    label is that text). keys: text pressed key by key on whatever has the focus, no text field needed. to_*: where a drag ends. path: a menu command ("File > Export"). pid: the app that must
    be in front, or nothing is done. was: the target's state as the brain saw it ("on", "off"). If that, the window or
    the focus is another by now, nothing is done and the error is "changed", so a slow effect of the last action is never
    answered with a second click. force: do it all the same (the brain has looked again).
    """

    type: Literal["drive.action"] = "drive.action"
    request_id: str
    action: Literal["click", "press", "double_click", "right_click", "drag", "scroll", "type_text", "keys", "key", "menu"]
    display_id: int | None = None
    x: float | None = None
    y: float | None = None
    ax_id: int | None = None
    role: str | None = None
    label: str | None = None
    to_x: float | None = None
    to_y: float | None = None
    to_ax_id: int | None = None
    to_role: str | None = None
    to_label: str | None = None
    text: str | None = None
    combo: str | None = None
    path: str | None = None
    dx: float | None = None
    dy: float | None = None
    pid: int | None = None
    was: str | None = None
    force: bool = False


class ActionRequest(Msg):
    """A quick action inside a talk turn (actions.py): open an app or website, or read the calendar or
    reminders. Only these; nothing here changes the user's data.

    Brain -> shell (shell/Clack/Control/QuickActions.swift); answered with action.result.
    open: target is an app name or an http(s) URL. Once it is in front, the shell reads the display
    display_id (Accessibility and on-screen text). For Calendar, view ("day" | "week") and day
    (YYYY-MM-DD) switch it to that view and date first.
    calendar: start and end ("YYYY-MM-DDTHH:MM", local). reminders: the open ones.
    with_app: the browser to open a website in.
    controls: a look at the front app for the act loop (act.py): its Accessibility elements, whose ids
    drive.action can press, with with_text the text on its display, with with_menus its menu commands.
    after: the request_id of the drive.action whose effect to wait for. The shell compares with the screen just before it,
    waits for a real reaction and then for quiet, and says how it went (ActionResult.outcome). expect: the effect to look
    for, which ends the wait the moment it is there: toggled (the target's state is another one), chosen (the target is
    on), focused (the keyboard is in it), text (the focused field holds expect_text), menu (one is open), page (another
    page, loaded). Without after, it is taken as it is now, at most settle_ms after the screen stops moving
    (shell/Clack/Capture/ScreenReader.swift, Core/Reaction.swift).
    """

    type: Literal["action.request"] = "action.request"
    request_id: str
    kind: Literal["open", "calendar", "reminders", "controls"]
    target: str = ""
    start: str = ""
    end: str = ""
    view: str = ""
    day: str = ""
    display_id: int | None = None
    with_text: bool = False
    with_app: str = ""
    settle_ms: int = 0
    with_menus: bool = False
    with_image: bool = False  # also a small picture of the front window (only when the act loop needs to see)
    after: str = ""
    expect: Literal["", "toggled", "chosen", "focused", "text", "menu", "page"] = ""
    expect_text: str = ""


class DirectRequest(Msg):
    """One everyday thing macOS can do itself (direct.py): reminders, events, notes, files, volume, dark mode, Wi-Fi, media,
    timers, screenshots, windows, tabs, apps, e-mail drafts. No clicking: the shell does it, reads it back and shows it.

    Brain -> shell (Control/DirectActions.swift); answered with direct.result. args: typed fields, see direct.parse.
    dry: only find what it is about (which file), do nothing yet, so the question before a delete can name it.
    """

    type: Literal["direct.request"] = "direct.request"
    request_id: str
    op: str
    args: dict[str, Any] = {}
    dry: bool = False


class DriveSessionMsg(Msg):
    """Drive mode on/off (arms the kill switch). Brain -> shell."""

    type: Literal["drive.session"] = "drive.session"
    active: bool
    job_id: str = ""


class HomeURL(Msg):
    """Phase 5: where the Home window loads its UI from (served by the brain). Brain -> shell."""

    type: Literal["home.url"] = "home.url"
    url: str


class Speak(Msg):
    """Short spoken line outside a turn (drive stop). Brain -> shell (caption)."""

    type: Literal["speak"] = "speak"
    text: str


class SettingsUpdate(Msg):
    """Settings the shell applies itself (hotkeys, captions, debug red dot, buddy color). Brain -> shell."""

    type: Literal["settings.update"] = "settings.update"
    values: dict[str, Any]


class ModelStep(Msg):
    """One thing Clack gets ready: a model (downloaded if missing, then loaded) or the warm-up.

    Sent inside models.progress; built by startup.StartupProgress.
    """

    id: str
    label: str
    detail: str = ""
    state: Literal["waiting", "downloading", "loading", "ready", "failed"] = "waiting"
    done_bytes: int | None = None
    total_bytes: int | None = None


class ModelsProgress(Msg):
    """Brain -> shell: how far Clack is with downloading and loading its models (startup and
    profile switches). Shown in the shell's first window; Home reads the same from /api/state.
    """

    type: Literal["models.progress"] = "models.progress"
    steps: list[ModelStep] = []
    ready: bool = False
    summary: str = ""
    error: str | None = None


BrainMessage = Annotated[
    Union[
        HelloAck, Status, SttPartial, SttFinal, AssistantSentence, SpeechSentenceStart, SpeechDone,
        OverlayPoint, OverlayDraw, OverlayClear, CardShow, SceneShow, SceneFocus, DiagramShow, DiagramFocus,
        InsertText, ErrorMsg,
        PermissionRequest, PermissionDismiss, DriveAction, DriveSessionMsg,
        HomeURL, Speak, SettingsUpdate, ModelsProgress, ActionRequest, DirectRequest,
    ],
    Field(discriminator="type"),
]
brain_adapter: TypeAdapter = TypeAdapter(BrainMessage)


def parse_brain_message(data: str | bytes | dict) -> Msg:
    """Parse a brain -> shell message (used by brain/tests/test_protocol.py).

    Calls: pydantic TypeAdapter. Needs: nothing.
    """
    if isinstance(data, dict):
        return brain_adapter.validate_python(data)
    return brain_adapter.validate_json(data)


def _types(union) -> list[str]:
    """List the `type` values of every class in a message union.

    Calls: typing.get_args. Needs: nothing.
    """
    import typing

    inner = typing.get_args(union)[0]  # Union[...] inside Annotated
    return [m.model_fields["type"].default for m in typing.get_args(inner)]


SHELL_TYPES = _types(ShellMessage)
BRAIN_TYPES = _types(BrainMessage)
