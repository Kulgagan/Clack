// TextInserter.swift: puts dictated or drafted text into the focused field.
//
// Calls: AX helpers (isSettable, string, range, focusedElement, element, pid), AXUIElementSetAttributeValue,
//     ChromiumBrowsers (Core/ChromiumBrowsers.swift),
//     NSPasteboard, CGEvent (Cmd+V), Carbon TIS / UCKeyTranslate (layout-aware key codes).
// Needs: Accessibility permission; EventTap.syntheticMarker on posted events.
// Used by: App/TurnController.swift (insert.text for dictation and drafts),
//     Control/InputSynth.swift (keyCode for key combos).

import ApplicationServices
import AppKit
import Carbon.HIToolbox
import ClackCore

/// Inserts text into the focused element (BUILD.md 15.5).
/// 1. AX: set kAXSelectedTextAttribute (inserts at the caret), verify via the value.
///    Skipped in a Chromium browser's own UI (address bar): see isChromiumBrowserUI.
/// 2. Paste fallback: save the pasteboard, write text + transient marker, post Cmd+V
///    with the layout-aware key code for "v", restore after 250 ms.
enum TextInserter {
    /// Outcome of an insert: success, method (ax / paste), error, caret start (for EditWatcher).
    struct Result { let ok: Bool; let method: String; let error: String?; let start: Int? }

    /// Insert via AX (single line, verified by reading the value back), otherwise paste.
    /// Calls: AX.string / isSettable / range / focusedElement, AXUIElementSetAttributeValue, paste.
    /// Needs: the element focused at turn start (falls back to the current focus).
    static func insert(_ text: String, into target: AXUIElement?, allowAX: Bool = true) -> Result {
        var el = target
        // If the captured element is gone or the app changed, insert into whatever is focused now.
        if let t = el, AX.string(t, kAXRoleAttribute as String).isEmpty { el = nil }
        if el == nil { el = AX.focusedElement() }
        if allowAX, let el, !text.contains("\n"), !isChromiumBrowserUI(el),
           AX.isSettable(el, kAXSelectedTextAttribute as String) {
            let before = AX.string(el, kAXValueAttribute as String)
            let startLoc = AX.range(el)?.location
            if AXUIElementSetAttributeValue(el, kAXSelectedTextAttribute as CFString, text as CFTypeRef) == .success {
                let after = AX.string(el, kAXValueAttribute as String)
                if after != before && after.contains(text) {
                    return Result(ok: true, method: "ax", error: nil, start: startLoc)
                }
            }
        }
        let start = el.flatMap { AX.range($0)?.location }
        return paste(text) ? Result(ok: true, method: "paste", error: nil, start: start)
                           : Result(ok: false, method: "paste", error: "could not post Cmd+V", start: nil)
    }

    /// True for a text field in a Chromium browser's own UI (address bar, find bar), not in a web page.
    /// An AX insert into Chrome's address bar skips its autocomplete, so Return goes dead for a while;
    /// paste runs it. Fields inside a page (under an AXWebArea) take AX inserts fine.
    /// Walks up the parents for at most 0.15 s; a slow or very deep walk counts as browser UI,
    /// which only means paste, and paste works everywhere.
    /// Calls: AX.pid / string / element, ChromiumBrowsers.contains, AXUIElementSetMessagingTimeout.
    /// Needs: Accessibility permission.
    static func isChromiumBrowserUI(_ el: AXUIElement) -> Bool {
        guard let bundle = NSRunningApplication(processIdentifier: AX.pid(el))?.bundleIdentifier,
              ChromiumBrowsers.contains(bundleId: bundle) else { return false }
        let deadline = ProcessInfo.processInfo.systemUptime + 0.15
        var node: AXUIElement? = el
        while let n = node, ProcessInfo.processInfo.systemUptime < deadline {
            AXUIElementSetMessagingTimeout(n, 0.05)
            let role = AX.string(n, kAXRoleAttribute as String)
            if role == "AXWebArea" { return false }
            if role == kAXWindowRole || role == kAXApplicationRole { return true }
            node = AX.element(n, kAXParentAttribute as String)
        }
        return true
    }

    // MARK: paste

    /// Save the pasteboard, write the text with transient/concealed markers, post Cmd+V,
    /// restore the original pasteboard after 250 ms.
    /// Calls: NSPasteboard, postCommandV. Needs: nothing else.
    static func paste(_ text: String) -> Bool {
        let pb = NSPasteboard.general
        let saved: [[(NSPasteboard.PasteboardType, Data)]] = (pb.pasteboardItems ?? []).map { item in
            item.types.compactMap { t in item.data(forType: t).map { (t, $0) } }
        }
        pb.clearContents()
        let item = NSPasteboardItem()
        item.setString(text, forType: .string)
        item.setData(Data(), forType: NSPasteboard.PasteboardType("org.nspasteboard.TransientType"))
        item.setData(Data(), forType: NSPasteboard.PasteboardType("org.nspasteboard.ConcealedType"))
        pb.writeObjects([item])
        let ok = postCommandV()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) {
            pb.clearContents()
            let items: [NSPasteboardItem] = saved.map { pairs in
                let it = NSPasteboardItem()
                for (t, d) in pairs { it.setData(d, forType: t) }
                return it
            }
            if !items.isEmpty { pb.writeObjects(items) }
        }
        return ok
    }

    /// Post Cmd+V with the layout-correct key code, marked synthetic. Calls: keyCode, CGEvent. Needs: nothing.
    static func postCommandV() -> Bool {
        let key = keyCode(for: "v") ?? CGKeyCode(kVK_ANSI_V)
        let src = CGEventSource(stateID: .hidSystemState)
        guard let down = CGEvent(keyboardEventSource: src, virtualKey: key, keyDown: true),
              let up = CGEvent(keyboardEventSource: src, virtualKey: key, keyDown: false) else { return false }
        down.flags = .maskCommand
        up.flags = .maskCommand
        down.setIntegerValueField(.eventSourceUserData, value: EventTap.syntheticMarker)
        up.setIntegerValueField(.eventSourceUserData, value: EventTap.syntheticMarker)
        down.post(tap: .cghidEventTap)
        up.post(tap: .cghidEventTap)
        return true
    }

    /// The key code that produces `char` in the current keyboard layout (TIS + UCKeyTranslate).
    /// Calls: TISCopyCurrentKeyboardLayoutInputSource, UCKeyTranslate. Needs: nothing.
    static func keyCode(for char: Character) -> CGKeyCode? {
        guard let src = TISCopyCurrentKeyboardLayoutInputSource()?.takeRetainedValue(),
              let ptr = TISGetInputSourceProperty(src, kTISPropertyUnicodeKeyLayoutData) else { return nil }
        let data = Unmanaged<CFData>.fromOpaque(ptr).takeUnretainedValue() as Data
        let target = String(char).lowercased()
        return data.withUnsafeBytes { raw -> CGKeyCode? in
            guard let layout = raw.baseAddress?.assumingMemoryBound(to: UCKeyboardLayout.self) else { return nil }
            for code in 0..<128 {
                var dead: UInt32 = 0
                var chars = [UniChar](repeating: 0, count: 4)
                var len = 0
                let st = UCKeyTranslate(layout, UInt16(code), UInt16(kUCKeyActionDown), 0, UInt32(LMGetKbdType()),
                                        OptionBits(kUCKeyTranslateNoDeadKeysBit), &dead, 4, &len, &chars)
                if st == noErr, len > 0, String(utf16CodeUnits: chars, count: len).lowercased() == target {
                    return CGKeyCode(code)
                }
            }
            return nil
        }
    }
}
