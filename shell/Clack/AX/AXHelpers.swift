// AXHelpers.swift: typed wrappers over the C Accessibility (AXUIElement) API.
//
// Calls: ApplicationServices AXUIElement* / AXValue* functions.
// Needs: Accessibility permission.
// Used by: AX/FocusedElement.swift, AX/AXSnapshot.swift, AX/TextInserter.swift, AX/EditWatcher.swift,
//     App/TurnController.swift, App/MenuBarController.swift, Control/DriveSession.swift.

import ApplicationServices
import AppKit

/// Small typed wrappers around the C Accessibility API.
/// Calls: AXUIElement C API. Needs: Accessibility permission.
enum AX {
    /// Raw attribute value or nil. Calls: AXUIElementCopyAttributeValue. Needs: nothing.
    static func attr(_ el: AXUIElement, _ name: String) -> CFTypeRef? {
        var v: CFTypeRef?
        let err = AXUIElementCopyAttributeValue(el, name as CFString, &v)
        return err == .success ? v : nil
    }

    /// Raw attribute value and why there is none: `.cannotComplete` is an app that did not answer in time, which is not the
    /// same as having nothing to say. Calls: AXUIElementCopyAttributeValue. Needs: nothing.
    static func ask(_ el: AXUIElement, _ name: String) -> (CFTypeRef?, AXError) {
        var v: CFTypeRef?
        let err = AXUIElementCopyAttributeValue(el, name as CFString, &v)
        return (err == .success ? v : nil, err)
    }

    /// Attribute as a string (numbers and attributed strings converted). Calls: attr. Needs: nothing.
    static func string(_ el: AXUIElement, _ name: String) -> String {
        text(attr(el, name))
    }

    /// The value of a control: "" when it has none, nil when it could not be read (and why). Calls: ask, text. Needs: nothing.
    static func value(_ el: AXUIElement) -> (String?, AXError) {
        let (v, e) = ask(el, kAXValueAttribute as String)
        return ([.success, .noValue, .attributeUnsupported].contains(e) ? text(v) : nil, e)
    }

    /// Strings, numbers and attributed strings as text, "" for anything else. Calls: nothing. Needs: nothing.
    private static func text(_ v: CFTypeRef?) -> String {
        if let s = v as? String { return s }
        if let n = v as? NSNumber { return n.stringValue }
        if let a = v as? NSAttributedString { return a.string }
        return ""
    }

    /// Attribute as a Bool. Calls: attr. Needs: nothing.
    static func bool(_ el: AXUIElement, _ name: String) -> Bool? {
        (attr(el, name) as? NSNumber)?.boolValue
    }

    /// Attribute as a child AXUIElement. Calls: attr. Needs: nothing.
    static func element(_ el: AXUIElement, _ name: String) -> AXUIElement? {
        guard let v = attr(el, name), CFGetTypeID(v) == AXUIElementGetTypeID() else { return nil }
        return (v as! AXUIElement)
    }

    /// Child elements. Calls: attr(kAXChildrenAttribute). Needs: nothing.
    static func children(_ el: AXUIElement) -> [AXUIElement] {
        guard let v = attr(el, kAXChildrenAttribute as String) as? [AXUIElement] else { return [] }
        return v
    }

    /// Attribute as a CGPoint. Calls: attr, AXValueGetValue. Needs: nothing.
    static func point(_ el: AXUIElement, _ name: String) -> CGPoint? {
        guard let v = attr(el, name), CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
        var p = CGPoint.zero
        return AXValueGetValue(v as! AXValue, .cgPoint, &p) ? p : nil
    }

    /// Attribute as a CGSize. Calls: attr, AXValueGetValue. Needs: nothing.
    static func size(_ el: AXUIElement, _ name: String) -> CGSize? {
        guard let v = attr(el, name), CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
        var s = CGSize.zero
        return AXValueGetValue(v as! AXValue, .cgSize, &s) ? s : nil
    }

    /// Element frame in global Quartz points.
    /// Calls: point, size. Needs: nothing.
    static func frame(_ el: AXUIElement) -> CGRect? {
        guard let p = point(el, kAXPositionAttribute as String), let s = size(el, kAXSizeAttribute as String) else { return nil }
        return CGRect(origin: p, size: s)
    }

    /// Selected text range (the caret). Calls: attr, AXValueGetValue. Needs: nothing.
    static func range(_ el: AXUIElement) -> CFRange? {
        guard let v = attr(el, kAXSelectedTextRangeAttribute as String), CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
        var r = CFRange()
        return AXValueGetValue(v as! AXValue, .cfRange, &r) ? r : nil
    }

    /// Screen rect of a text range (for the caret bubble). Calls: AXUIElementCopyParameterizedAttributeValue. Needs: nothing.
    static func bounds(forRange r: CFRange, in el: AXUIElement) -> CGRect? {
        var range = r
        guard let rv = AXValueCreate(.cfRange, &range) else { return nil }
        var out: CFTypeRef?
        let err = AXUIElementCopyParameterizedAttributeValue(el, kAXBoundsForRangeParameterizedAttribute as CFString, rv, &out)
        guard err == .success, let out, CFGetTypeID(out) == AXValueGetTypeID() else { return nil }
        var rect = CGRect.zero
        return AXValueGetValue(out as! AXValue, .cgRect, &rect) ? rect : nil
    }

    /// True if the attribute can be set. Calls: AXUIElementIsAttributeSettable. Needs: nothing.
    static func isSettable(_ el: AXUIElement, _ name: String) -> Bool {
        var settable: DarwinBoolean = false
        return AXUIElementIsAttributeSettable(el, name as CFString, &settable) == .success && settable.boolValue
    }

    /// Owning process id. Calls: AXUIElementGetPid. Needs: nothing.
    static func pid(_ el: AXUIElement) -> pid_t {
        var p: pid_t = 0
        AXUIElementGetPid(el, &p)
        return p
    }

    /// The system-wide AX element. Calls: AXUIElementCreateSystemWide. Needs: nothing.
    static var systemWide: AXUIElement { AXUIElementCreateSystemWide() }

    /// The focused UI element across all apps: the focused app, then that app's focused element, asked with
    /// a 0.25 s timeout. This runs on the main thread at every turn start and
    /// as TextInserter's fallback; asking the system-wide element directly waited the 6 s default when the
    /// front app was hung, freezing the shell and its hotkeys. Only this question gets the short timeout:
    /// the process-wide default (other AX calls, drive presses, pastes into slow apps) stays as it was.
    /// Calls: element, AXUIElementSetMessagingTimeout. Needs: nothing.
    static func focusedElement() -> AXUIElement? {
        guard let app = element(systemWide, kAXFocusedApplicationAttribute as String) else { return nil }
        AXUIElementSetMessagingTimeout(app, 0.25)
        return element(app, kAXFocusedUIElementAttribute as String)
    }

    /// Title of an app's focused window (sent as turn.begin.window_title). Calls: AXUIElementCreateApplication, element, string. Needs: nothing.
    static func focusedWindowTitle(pid: pid_t) -> String {
        let app = AXUIElementCreateApplication(pid)
        // Read on the main thread as a turn starts: a hung app must not hold it for the 6 s default.
        AXUIElementSetMessagingTimeout(app, 0.5)
        guard let w = element(app, kAXFocusedWindowAttribute as String) else { return "" }
        return string(w, kAXTitleAttribute as String)
    }
}
