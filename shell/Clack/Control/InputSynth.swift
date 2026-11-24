// InputSynth.swift: synthetic mouse and keyboard events for drive mode.
//
// Calls: CGEvent (mouse, scroll, keyboard), Carbon key codes, TextInserter.keyCode (layout-aware keys).
// Needs: Accessibility permission (to post events); EventTap.syntheticMarker so the kill
//     switch ignores these events.
// Used by: Control/DriveSession.swift (fallback when an AX action is not possible).

import AppKit
import Carbon.HIToolbox
import CoreGraphics
import SidekickCore

/// Synthetic mouse and keyboard events, all marked so the event tap can tell
/// them apart from the user's own input (BUILD.md 17.4).
enum InputSynth {
    private static var heldKeys = Set<CGKeyCode>()
    private static let source = CGEventSource(stateID: .hidSystemState)

    /// Tag an event with the synthetic marker. Calls: CGEvent.setIntegerValueField. Needs: EventTap.syntheticMarker.
    private static func mark(_ e: CGEvent) -> CGEvent {
        e.setIntegerValueField(.eventSourceUserData, value: EventTap.syntheticMarker)
        return e
    }

    /// Move the mouse to a global point. Calls: CGEvent post. Needs: nothing.
    static func move(to p: CGPoint) {
        CGEvent(mouseEventSource: source, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left).map { mark($0).post(tap: .cghidEventTap) }
    }

    /// Move, then left-click at a global point. Calls: move, CGEvent post. Needs: nothing.
    static func click(at p: CGPoint) {
        move(to: p)
        usleep(30_000)
        CGEvent(mouseEventSource: source, mouseType: .leftMouseDown, mouseCursorPosition: p, mouseButton: .left).map { mark($0).post(tap: .cghidEventTap) }
        usleep(30_000)
        CGEvent(mouseEventSource: source, mouseType: .leftMouseUp, mouseCursorPosition: p, mouseButton: .left).map { mark($0).post(tap: .cghidEventTap) }
    }

    /// Scroll by pixels, optionally after moving to a point. Calls: move, CGEvent(scrollWheelEvent2Source:). Needs: nothing.
    static func scroll(dx: Double, dy: Double, at p: CGPoint?) {
        if let p { move(to: p) }
        CGEvent(scrollWheelEvent2Source: source, units: .pixel, wheelCount: 2, wheel1: Int32(dy), wheel2: Int32(dx), wheel3: 0)
            .map { mark($0).post(tap: .cghidEventTap) }
    }

    /// Type text one character at a time as Unicode key events. Calls: CGEvent.keyboardSetUnicodeString. Needs: nothing.
    static func type(_ text: String) {
        for ch in text {
            let utf16 = Array(String(ch).utf16)
            for down in [true, false] {
                guard let e = CGEvent(keyboardEventSource: source, virtualKey: 0, keyDown: down) else { continue }
                e.keyboardSetUnicodeString(stringLength: utf16.count, unicodeString: utf16)
                mark(e).post(tap: .cghidEventTap)
            }
            usleep(8_000)
        }
    }

    /// Named keys accepted in combos. Calls: nothing. Needs: Carbon kVK_* codes.
    static let named: [String: Int] = [
        "return": kVK_Return, "enter": kVK_Return, "tab": kVK_Tab, "space": kVK_Space, "delete": kVK_Delete,
        "escape": kVK_Escape, "esc": kVK_Escape, "left": kVK_LeftArrow, "right": kVK_RightArrow, "up": kVK_UpArrow,
        "down": kVK_DownArrow, "home": kVK_Home, "end": kVK_End, "pageup": kVK_PageUp, "pagedown": kVK_PageDown,
        "f1": kVK_F1, "f2": kVK_F2, "f3": kVK_F3, "f4": kVK_F4, "f5": kVK_F5,
    ]

    /// Calls: TextInserter.keyCode, CGEvent post. Needs: nothing; returns false for unknown keys.
    /// Press a combo like "cmd+shift+n" or "return".
    @discardableResult
    static func key(_ combo: String) -> Bool {
        let parts = combo.lowercased().split(separator: "+").map(String.init)
        guard let keyName = parts.last else { return false }
        var flags: CGEventFlags = []
        for p in parts.dropLast() {
            switch p {
            case "cmd", "command": flags.insert(.maskCommand)
            case "shift": flags.insert(.maskShift)
            case "ctrl", "control": flags.insert(.maskControl)
            case "opt", "option", "alt": flags.insert(.maskAlternate)
            default: break
            }
        }
        let code: CGKeyCode
        if let n = named[keyName] { code = CGKeyCode(n) }
        else if keyName.count == 1, let c = TextInserter.keyCode(for: Character(keyName)) { code = c }
        else { return false }
        for down in [true, false] {
            guard let e = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: down) else { return false }
            e.flags = flags
            if down { heldKeys.insert(code) } else { heldKeys.remove(code) }
            mark(e).post(tap: .cghidEventTap)
        }
        return true
    }

    /// Kill switch: release anything we might be holding.
    /// Calls: CGEvent post. Needs: nothing.
    static func releaseAll() {
        for code in heldKeys {
            CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: false).map { mark($0).post(tap: .cghidEventTap) }
        }
        heldKeys.removeAll()
    }
}
