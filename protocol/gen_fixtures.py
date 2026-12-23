"""Write one fixture per protocol message type into protocol/fixtures/.

Run: uv run --project brain python protocol/gen_fixtures.py

Calls: clack_brain.protocol (SHELL_TYPES, BRAIN_TYPES, shell_adapter,
    brain_adapter) to validate every example before writing it.
Needs: an example in EXAMPLES for every message type in brain/clack_brain/protocol.py.
Used by: developers after changing protocol.py. The fixtures are decoded by
    brain/tests/test_protocol.py and shell/ClackTests/CoreTests.swift, which keeps
    the Python models and the Swift Codable mirror (Core/Messages.swift) in sync.
"""

import json
from pathlib import Path

from clack_brain import protocol as P

TINY_JPEG = "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
T = "3f2c1a9e-5b7d-4c1e-9a2b-0d4e6f8a1b2c"
DISP = {"id": 1, "size_pt": [1440, 932], "scale": 2.0}

EXAMPLES = {
    "hello": {"shell_version": "0.1.0", "displays": [{"id": 1, "frame_global": [0, 0, 1440, 932], "scale": 2.0}, {"id": 2, "frame_global": [1440, -200, 1920, 1080], "scale": 1.0}], "permissions": {"screen": True, "mic": True, "ax": True, "input_monitoring": False}},
    "turn.begin": {"turn_id": T, "mode": "talk", "frontmost_app": {"bundle_id": "com.apple.systempreferences", "name": "System Settings", "pid": 4242}, "window_title": "Displays", "display": DISP, "focused_element": {"role": "AXTextField", "is_secure": False, "app_bundle_id": "com.apple.systempreferences", "caret_rect_pt": [300, 200, 1, 16]}},
    "turn.screenshot": {"turn_id": T, "full": {"jpeg_b64": TINY_JPEG, "w_px": 1, "h_px": 1}},
    "turn.ax_snapshot": {"turn_id": T, "elements": [{"id": 1, "role": "AXButton", "subrole": "", "title": "Night Shift...", "description": "", "value": "", "help": "", "frame": [1100, 640, 120, 28], "enabled": True}]},
    "turn.screen_text": {"turn_id": T, "items": [{"text": "Compressor", "frame": [637, 248, 112, 23]}, {"text": "Expansion valve", "frame": [637, 727, 147, 22]}]},
    "turn.stroke": {"turn_id": T, "points": [[410, 220, 0], [690, 230, 120], [680, 300, 260], [415, 290, 400]], "kind": "circle", "bbox": [410, 220, 690, 300]},
    "turn.text": {"turn_id": T, "text": "how do I export this as a PDF?"},
    "turn.end": {"turn_id": T, "reason": "released"},
    "ui.part_clicked": {"turn_id": T, "scene_id": "sc_1a2b3c", "part_id": "crankshaft"},
    "ui.scene_closed": {"scene_id": "sc_1a2b3c"},
    "ui.card_closed": {"card_id": "card_01"},
    "interrupt": {"reason": "escape"},
    "dictation.edit_observed": {"turn_id": T, "inserted": "Ask Shivon about it.", "now": "Ask Siobhan about it."},
    "insert.result": {"turn_id": T, "ok": True, "method": "paste"},
    "settings.changed": {"key": "voice.captions", "value": False},
    "permission.response": {"request_id": "perm_7", "decision": "once"},
    "drive.result": {"request_id": "drv_3", "ok": True, "method": "ax"},
    "drive.killed": {"reason": "mouse_moved"},
    "system.event": {"kind": "audio_output"},
    "direct.result": {"request_id": "dir_1", "ok": True, "data": {"title": "call mom", "due": "2026-12-22T17:00", "list": "Reminders", "timed": True}, "choices": [], "undo": {"op": "reminder.remove", "args": {"id": "A1"}}},
    "action.result": {"request_id": "act_1", "ok": True, "items": [{"title": "Standup", "start": "2026-12-16T09:00", "end": "2026-12-16T09:30", "all_day": False, "source": "Work", "location": ""}, {"title": "Mom's birthday", "start": "2026-12-16T00:00", "end": "2026-12-17T00:00", "all_day": True, "source": "Family"}], "app": {"bundle_id": "com.apple.iCal", "name": "Calendar", "pid": 812}, "window_title": "Calendar", "elements": [{"id": 4, "role": "AXButton", "subrole": "", "title": "Today", "description": "", "value": "", "help": "", "frame": [610, 40, 52, 24], "enabled": True, "hint": "today", "area": 1, "row": 2}], "screen_text": [{"text": "Standup", "frame": [300, 240, 80, 16]}], "areas": [{"kind": "toolbar", "name": "", "frame": [200, 30, 1000, 52]}], "display_id": 1, "window_frame": [200, 30, 1000, 700], "menus": ["File", "File > New Event (cmd+n)"], "focused": {"role": "AXTextField", "secure": False, "frame": [610, 80, 200, 22], "value": ""}, "read_ms": 180, "below": ["AXButton Send"], "moved": [[420, 260, 90, 90]], "outcome": "confirmed", "waited_ms": 210, "signs": ["value", "picture"], "cut": "time", "image": {"jpeg_b64": TINY_JPEG, "w_px": 1, "h_px": 1}, "image_frame": [200, 30, 1000, 700]},
    "hello.ack": {"brain_version": "0.1.0", "profile": "balanced", "models_loaded": ["qwen3_5_9b", "qwen3_5_2b", "parakeet", "kokoro"], "engine": "mlx"},
    "status": {"state": "thinking"},
    "stt.partial": {"turn_id": T, "text": "where do I turn on"},
    "stt.final": {"turn_id": T, "text": "Where do I turn on Night Shift?"},
    "assistant.sentence": {"turn_id": T, "idx": 0, "text": "It's in Displays, under the Night Shift button."},
    "speech.sentence_start": {"turn_id": T, "idx": 0, "word_ms": [0, 298, 360, 635], "duration_ms": 1330},
    "speech.done": {"turn_id": T},
    "overlay.point": {"turn_id": T, "idx": 0, "display_id": 1, "x": 1160, "y": 654, "label": "Night Shift...", "snapped": True},
    "overlay.draw": {"turn_id": T, "idx": 1, "display_id": 1, "shape": {"kind": "circle", "x1": 400, "y1": 210, "x2": 700, "y2": 310}, "label": "this chart"},
    "overlay.clear": {"turn_id": T},
    "card.show": {"turn_id": T, "idx": 1, "card_id": "card_01", "title": "Shortcut", "body": "Press **Cmd+Shift+4**, then drag.", "anchor": {"display_id": 1, "x": 1160, "y": 654}},
    "scene.show": {"scene_id": "sc_1a2b3c", "scene": {"title": "Desk lamp", "up": "y", "parts": [{"id": "base", "name": "Base", "description": "Heavy disc that keeps the lamp stable.", "group": "stand", "shape": {"type": "cylinder", "radiusTop": 1, "radiusBottom": 1.1, "height": 0.3}, "position": [0, 0, 0], "rotation": [0, 0, 0], "color": "#333333", "material": "metal"}], "annotations": []}},
    "scene.focus": {"scene_id": "sc_1a2b3c", "part_id": "base"},
    "diagram.show": {"turn_id": T, "idx": 1, "diagram_id": "dg_1a2b3c", "title": "Water cycle", "width": 420, "height": 300, "shape": "ring",
                     "boxes": [{"id": "evaporation", "label": "Evaporation", "note": "sun heats water", "x": 152, "y": 28, "w": 116, "h": 62, "name_lines": ["Evaporation"], "note_lines": ["sun heats water"]},
                               {"id": "rain", "label": "Rain", "x": 152, "y": 210, "w": 116, "h": 43, "name_lines": ["Rain"], "note_lines": []}],
                     "routes": [{"src": "evaporation", "dst": "rain", "label": "cools", "kind": "arrow", "path": "M210,96 Q300,150 210,204", "lx": 255, "ly": 150}]},
    "diagram.focus": {"turn_id": T, "idx": 2, "diagram_id": "dg_1a2b3c", "node_id": "rain"},
    "insert.text": {"turn_id": T, "text": "Thursday works for me. See you then.", "purpose": "draft", "allow_newlines": False},
    "error": {"code": "screen_capture_denied", "message": "Screen Recording permission is off.", "turn_id": T},
    "permission.request": {"request_id": "perm_7", "title": "Delete \"Invoice.pdf\"?", "detail": "Clack is about to click Move to Trash in Finder.", "allow_always": False},
    "permission.dismiss": {"request_id": "perm_7"},
    "drive.action": {"request_id": "drv_3", "action": "drag", "display_id": 1, "x": 1160, "y": 654, "ax_id": 17, "role": "AXRow", "label": "Invoice.pdf", "to_x": 220, "to_y": 310, "to_role": "AXStaticText", "to_label": "Archive", "pid": 812, "was": "off", "force": False},
    "drive.session": {"active": True, "job_id": "turn_1"},
    "direct.request": {"request_id": "dir_1", "op": "reminder.add", "args": {"title": "call mom", "due": "2026-12-22T17:00"}, "dry": False},
    "action.request": {"request_id": "act_1", "kind": "open", "target": "Calendar", "view": "day", "day": "2026-12-16", "display_id": 1, "with_text": False, "with_app": "", "settle_ms": 1200, "with_menus": True, "with_image": True, "after": "drv_3", "expect": "text", "expect_text": "buy eggs"},
    "home.url": {"url": "http://127.0.0.1:8765/home?token=dev"},
    "speak": {"text": "Okay, you've got it."},
    "settings.update": {"values": {"hotkeys.talk": "ctrl+option", "hotkeys.dictate": "fn+ctrl", "hotkeys.typed": "ctrl ctrl", "hotkeys.home": "ctrl+cmd+a", "voice.captions": True, "debug.save_captures": False, "buddy.color": "#FF5A36"}},
    "models.progress": {"steps": [
        {"id": "stt", "label": "Speech recognition", "detail": "parakeet-tdt-0.6b-v2", "state": "downloading", "done_bytes": 520000000, "total_bytes": 1240000000},
        {"id": "tts", "label": "Voice", "detail": "Kokoro-82M-bf16", "state": "waiting"},
        {"id": "qwen3_5_2b", "label": "Small model", "detail": "Qwen3.5-2B-mlx-4bit", "state": "waiting"},
        {"id": "qwen3_5_9b", "label": "Main model", "detail": "Qwen3.5-9B-mlx-4bit", "state": "waiting"},
        {"id": "warmup", "label": "Warm-up", "detail": "First conversation", "state": "waiting"}],
        "ready": False, "summary": "Downloading speech recognition · 41%"},
}


MAP_EXAMPLE = ("Ordering online; You: Pick item, Pay, Get parcel; Shop: Check stock?, Charge card, Ship order; "
               "Bank: Approve payment?; Pick item -> Check stock? -> Pay: in stock; Check stock? -> Pick item: sold out; "
               "Pay -> Approve payment? -> Charge card: yes; Approve payment? -> Pay: declined; "
               "Charge card -> Ship order -> Order database; Ship order -> Get parcel")


def main():
    """Validate each example against its pydantic model and write protocol/fixtures/<type>.json.

    Calls: protocol.shell_adapter / brain_adapter.validate_python. Needs: EXAMPLES above.
    """
    out =Path(__file__).parent / "fixtures"
    out.mkdir(exist_ok=True)
    for t in P.SHELL_TYPES + P.BRAIN_TYPES:
        data = {"type": t, **EXAMPLES[t]}
        adapter = P.shell_adapter if t in P.SHELL_TYPES else P.brain_adapter
        adapter.validate_python(data)
        (out / f"{t}.json").write_text(json.dumps(data, indent=2) + "\n")
    # a second diagram.show: a real process map (lanes, decisions, data store, loops), so both sides
    # also decode the richer payload
    from clack_brain.diagram.manager import DiagramManager

    dm = DiagramManager()
    d = dm.build(MAP_EXAMPLE, detailed=True)
    data = json.loads(dm.show_msg(d, T, 1).model_dump_json())
    data["diagram_id"] = "dg_map01"
    P.brain_adapter.validate_python(data)
    (out / "diagram.show.map.json").write_text(json.dumps(data, indent=2) + "\n")
    print(f"wrote {len(P.SHELL_TYPES) + len(P.BRAIN_TYPES) + 1} fixtures")


if __name__ == "__main__":
    main()
