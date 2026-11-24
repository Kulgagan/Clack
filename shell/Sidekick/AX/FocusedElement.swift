import ApplicationServices
import AppKit
import SidekickCore

/// The element focused at turn.begin (BUILD.md 15.2): role, secure flag, caret rect.
struct FocusedElement {
    let element: AXUIElement?
    let info: FocusedElementInfo
    let pid: pid_t

    static func capture(display: DisplayGeometry?) -> FocusedElement {
        let front = NSWorkspace.shared.frontmostApplication
        let bundle = front?.bundleIdentifier ?? ""
        guard let el = AX.focusedElement() else {
            return FocusedElement(element: nil, info: FocusedElementInfo(role: "", isSecure: false, appBundleId: bundle), pid: front?.processIdentifier ?? 0)
        }
        AXUIElementSetMessagingTimeout(el, 0.1)
        let role = AX.string(el, kAXRoleAttribute as String)
        let subrole = AX.string(el, kAXSubroleAttribute as String)
        let secure = subrole == "AXSecureTextField" || role == "AXSecureTextField"
        var caret: [Double]? = nil
        if let r = AX.range(el), let rect = AX.bounds(forRange: CFRange(location: r.location, length: max(r.length, 0)), in: el),
           let d = display, rect.width >= 0, rect.height > 0 {
            caret = [rect.minX - d.x, rect.minY - d.y, max(rect.width, 1), rect.height]
        }
        let pid = AX.pid(el)
        let appBundle = NSRunningApplication(processIdentifier: pid)?.bundleIdentifier ?? bundle
        return FocusedElement(element: el, info: FocusedElementInfo(role: role, isSecure: secure, appBundleId: appBundle, caretRectPt: caret), pid: pid)
    }
}
