// InputSynth.swift: synthetic mouse and keyboard events for drive mode.
//
// Calls: CGEvent (mouse, scroll, keyboard), Carbon key codes, TextInserter.keyCode (layout-aware keys).
// Needs: Accessibility permission (to post events); EventTap.syntheticMarker so the kill
//     switch ignores these events.
// Used by: Control/DriveSession.swift, Control/QuickActions.swift (Calendar's shortcuts).

import AppKit
import Carbon.HIToolbox
import CoreGraphics
import ClackCore
import os

/// Set once when the user takes over; checked between characters, scroll steps and drag steps.
/// Calls: OSAllocatedUnfairLock. Needs: nothing.
final class StopFlag: Sendable {
    private let on = OSAllocatedUnfairLock(initialState: false)
    func set() { on.withLock { $0 = true } }
    var isSet: Bool { on.withLock { $0 } }
}

/// Synthetic mouse and keyboard events, all marked so the event tap can tell
/// them apart from the user's own input (BUILD.md 17.4).
enum InputSynth {
    private static var heldKeys = Set<CGKeyCode>()
    private static let heldButton = OSAllocatedUnfairLock<CGPoint?>(initialState: nil)  // where a drag is holding the button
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

    /// One mouse event with no modifier keys held (the talk keys may only just have been let go).
    /// Calls: CGEvent post. Needs: nothing.
    private static func mouse(_ type: CGEventType, _ p: CGPoint, button: CGMouseButton = .left, clicks: Int64 = 1) {
        guard let e = CGEvent(mouseEventSource: source, mouseType: type, mouseCursorPosition: p, mouseButton: button) else { return }
        e.flags = []
        e.setIntegerValueField(.mouseEventClickState, value: clicks)
        mark(e).post(tap: .cghidEventTap)
    }

    /// Move, then click at a global point: once, twice (double-click), or with the right button.
    /// Calls: move, mouse. Needs: nothing.
    static func click(at p: CGPoint, count: Int = 1, right: Bool = false) {
        move(to: p)
        usleep(25_000)
        for n in 1...max(1, count) {
            mouse(right ? .rightMouseDown : .leftMouseDown, p, button: right ? .right : .left, clicks: Int64(n))
            usleep(20_000)
            mouse(right ? .rightMouseUp : .leftMouseUp, p, button: right ? .right : .left, clicks: Int64(n))
            usleep(20_000)
        }
    }

    /// Press at one point, move to another in small steps, let go there. Apps only start a drag after a short
    /// hold and a few moves. If the user takes over, the button is released where it is (releaseAll); false.
    /// Calls: move, mouse. Needs: nothing.
    static func drag(from a: CGPoint, to b: CGPoint, stop: StopFlag) async -> Bool {
        move(to: a)
        try? await Task.sleep(nanoseconds: 40_000_000)
        heldButton.withLock { $0 = a }
        mouse(.leftMouseDown, a)
        try? await Task.sleep(nanoseconds: 120_000_000)
        let steps = max(12, min(40, Int(hypot(b.x - a.x, b.y - a.y) / 20)))
        for i in 1...steps {
            if stop.isSet { return false }
            let k = CGFloat(i) / CGFloat(steps), e = k * k * (3 - 2 * k)
            let p = CGPoint(x: a.x + (b.x - a.x) * e, y: a.y + (b.y - a.y) * e)
            heldButton.withLock { $0 = p }
            mouse(.leftMouseDragged, p)
            try? await Task.sleep(nanoseconds: 12_000_000)
        }
        try? await Task.sleep(nanoseconds: 120_000_000)  // the drop target lights up
        guard heldButton.withLock({ h -> CGPoint? in defer { h = nil }; return h }) != nil else { return false }
        mouse(.leftMouseUp, b)
        return true
    }

    /// Scroll by pixels at a point, in a few smooth steps. Calls: move, CGEvent(scrollWheelEvent2Source:).
    static func scroll(dx: Double, dy: Double, at p: CGPoint, stop: StopFlag) async {
        move(to: p)
        let steps = max(1, min(12, Int(max(abs(dx), abs(dy)) / 60)))
        for _ in 0..<steps {
            if stop.isSet { return }
            CGEvent(scrollWheelEvent2Source: source, units: .pixel, wheelCount: 2, wheel1: Int32(dy / Double(steps)),
                    wheel2: Int32(dx / Double(steps)), wheel3: 0).map { e in e.flags = []; mark(e).post(tap: .cghidEventTap) }
            try? await Task.sleep(nanoseconds: 12_000_000)
        }
    }

    /// Type text one character at a time as Unicode key events, waiting off the main thread so Esc and the mouse
    /// are heard between characters. False if the user took over. Calls: CGEvent.keyboardSetUnicodeString.
    /// `gap`: the pause between characters. Games that listen for keys need real key codes and a slower pace, so with a
    /// longer gap each letter goes out as the key that types it.
    static func type(_ text: String, stop: StopFlag, gap: UInt64 = 5_000_000) async -> Bool {
        for ch in text {
            if stop.isSet { return false }
            let utf16 = Array(String(ch).utf16)
            for down in [true, false] {
                let code = gap > 20_000_000 ? TextInserter.keyCode(for: Character(ch.lowercased())) ?? 0 : 0
                guard let e = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: down) else { continue }
                e.flags = []
                e.keyboardSetUnicodeString(stringLength: utf16.count, unicodeString: utf16)
                mark(e).post(tap: .cghidEventTap)
            }
            try? await Task.sleep(nanoseconds: gap)
        }
        return true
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
        if let p = heldButton.withLock({ h -> CGPoint? in defer { h = nil }; return h }) { mouse(.leftMouseUp, p) }
    }
}
