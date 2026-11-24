import ApplicationServices
import AppKit
import Carbon.HIToolbox

/// Inserts text into the focused element (BUILD.md 15.5).
/// 1. AX: set kAXSelectedTextAttribute (inserts at the caret), verify via the value.
/// 2. Paste fallback: save the pasteboard, write text + transient marker, post Cmd+V
///    with the layout-aware key code for "v", restore after 250 ms.
enum TextInserter {
    struct Result { let ok: Bool; let method: String; let error: String?; let start: Int? }

    static func insert(_ text: String, into target: AXUIElement?, allowAX: Bool = true) -> Result {
        var el = target
        // If the captured element is gone or the app changed, insert into whatever is focused now.
        if let t = el, AX.string(t, kAXRoleAttribute as String).isEmpty { el = nil }
        if el == nil { el = AX.focusedElement() }
        if allowAX, let el, !text.contains("\n"), AX.isSettable(el, kAXSelectedTextAttribute as String) {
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

    // MARK: paste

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
