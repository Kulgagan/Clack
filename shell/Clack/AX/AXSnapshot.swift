// AXSnapshot.swift: collects the frontmost window's Accessibility elements for snapping.
//
// Calls: AX helpers, AXUIElementCopyMultipleAttributeValues, AXUIElementSetAttributeValue
//     (AXManualAccessibility for Electron apps).
// Needs: Accessibility permission; the display geometry (Core/DisplayMap.swift).
// Used by: App/TurnController.swift (turn.ax_snapshot), Capture/ScreenReader.swift and
//     Control/DriveSession.swift (what can be clicked now, and the id -> element map for presses), App/MenuBarController.swift (eval capture).
//     The brain snaps points to these in brain/clack_brain/vision/snap.py.

import ApplicationServices
import AppKit
import ClackCore

/// Walks the frontmost app's focused window (BUILD.md 11.1): max depth 30,
/// max 400 elements, 150 ms budget, visible only, frames in display-local points.
enum AXSnapshot {
    /// Roles worth reporting (interactive controls and short labels). Calls: nothing. Needs: nothing.
    static let keepRoles: Set<String> = [
        "AXButton", "AXMenuItem", "AXMenuBarItem", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXTextField",
        "AXTextArea", "AXTab", "AXLink", "AXRow", "AXCell", "AXImage", "AXStaticText", "AXComboBox", "AXSlider",
        "AXSwitch", "AXDisclosureTriangle", "AXMenuButton", "AXSearchField", "AXIncrementor", "AXColorWell",
        "AXSegmentedControl", "AXRadioGroup", "AXHeading",
        "AXWebArea",  // where the page is: the brain tells it apart from the browser around it
    ]
    /// What the last capture found below the window's edge. Read right after capture, on the same thread.
    private(set) static var lastBelow: [String] = []
    private static var manualAXDone = Set<pid_t>()

    /// Electron apps expose a sparse tree unless AXManualAccessibility is set.
    /// Calls: AXUIElementSetAttributeValue (once per process). Needs: nothing.
    static func enableManualAccessibility(pid: pid_t) {
        guard !manualAXDone.contains(pid) else { return }
        manualAXDone.insert(pid)
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)
    }

    /// Depth-first walk of the focused window and open menus within the time/element budget.
    /// Returns protocol elements (display-local frames, ids from 1) and an id -> AXUIElement map.
    /// Calls: enableManualAccessibility, AX.element / children / string,
    ///     AXUIElementCopyMultipleAttributeValues. Needs: the target pid and display.
    static func capture(pid: pid_t, display: DisplayGeometry, budget: TimeInterval = 0.150,
                        maxElements: Int = 400, maxDepth: Int = 30) -> ([AXElementInfo], [Int: AXUIElement]) {
        let start = ProcessInfo.processInfo.systemUptime
        enableManualAccessibility(pid: pid)
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.05)
        var roots: [AXUIElement] = []
        if let w = AX.element(app, kAXFocusedWindowAttribute as String) { roots.append(w) }
        if let bar = AX.element(app, kAXMenuBarAttribute as String) {
            // include open menus only (an open menu bar item has AXMenu children)
            for item in AX.children(bar) where AX.children(item).contains(where: { AX.string($0, kAXRoleAttribute as String) == "AXMenu" }) {
                roots.append(item)
            }
        }
        // A context menu or an open pop-up is not under the window: the focused element is in it (or is it).
        if var n = AX.element(app, kAXFocusedUIElementAttribute as String) {
            for _ in 0..<4 {
                if AX.string(n, kAXRoleAttribute as String) == (kAXMenuRole as String) { roots.append(n); break }
                guard let p = AX.element(n, kAXParentAttribute as String) else { break }
                n = p
            }
        }
        for m in AX.children(app) where AX.string(m, kAXRoleAttribute as String) == (kAXMenuRole as String) { roots.append(m) }
        let displayRect = CGRect(x: display.x, y: display.y, width: display.width, height: display.height)
        var out: [AXElementInfo] = []
        var refs: [Int: AXUIElement] = [:]
        var stack: [(AXUIElement, Int)] = roots.map { ($0, 0) }
        let attrs = [kAXRoleAttribute, kAXSubroleAttribute, kAXTitleAttribute, kAXDescriptionAttribute,
                     kAXValueAttribute, kAXHelpAttribute, kAXPositionAttribute, kAXSizeAttribute, kAXEnabledAttribute] as [CFString]
        var nextId = 1
        lastBelow = []
        let bottom = roots.first.flatMap { AX.frame($0)?.maxY } ?? displayRect.maxY
        while let (el, depth) = stack.popLast() {
            if ProcessInfo.processInfo.systemUptime - start > budget || out.count >= maxElements { break }
            var valuesRef: CFArray?
            guard AXUIElementCopyMultipleAttributeValues(el, attrs as CFArray, AXCopyMultipleAttributeOptions(rawValue: 0), &valuesRef) == .success,
                  let values = valuesRef as? [AnyObject], values.count == attrs.count else { continue }
            /// String value of attribute i (numbers allowed for AXValue). Calls: nothing. Needs: nothing.
            func str(_ i: Int) -> String {
                let v = values[i]
                if let s = v as? String { return s }
                if let n = v as? NSNumber, i == 4 { return n.stringValue }
                return ""
            }
            let role = str(0)
            var frame: CGRect?
            if CFGetTypeID(values[6]) == AXValueGetTypeID(), CFGetTypeID(values[7]) == AXValueGetTypeID() {
                var p = CGPoint.zero, s = CGSize.zero
                AXValueGetValue(values[6] as! AXValue, .cgPoint, &p)
                AXValueGetValue(values[7] as! AXValue, .cgSize, &s)
                frame = CGRect(origin: p, size: s)
            }
            if let f = frame, f.minY >= bottom - 4, lastBelow.count < 14, keepRoles.contains(role), role != "AXImage", role != "AXMenuItem" {
                let name = [str(2), str(3), str(4)].first { !$0.isEmpty } ?? ""
                if !name.isEmpty { lastBelow.append("\(role) \(name.prefix(40))") }
                continue  // out of sight: a click there would land on another window
            }
            let visible = frame.map { $0.width > 0 && $0.height > 0 && $0.intersects(displayRect) } ?? false
            if visible, let f = frame, keepRoles.contains(role) {
                let title = str(2), desc = str(3)
                var value = str(4)
                if value.count > 80 { value = String(value.prefix(80)) }
                let keep: Bool
                if role == "AXStaticText" { keep = (title + value).count > 0 && (title + value).count < 60 }
                else if role == "AXImage" { keep = !desc.isEmpty || !title.isEmpty }
                else if role == "AXRow" || role == "AXCell" { keep = !(title + desc + value).isEmpty }
                else { keep = true }
                if keep {
                    let clipped = f.intersection(displayRect)
                    let info = AXElementInfo(
                        id: nextId, role: role, subrole: str(1), title: title, description: desc, value: value, help: str(5),
                        frame: [clipped.minX - display.x, clipped.minY - display.y, clipped.width, clipped.height],
                        enabled: (values[8] as? NSNumber)?.boolValue ?? true)
                    out.append(info)
                    refs[nextId] = el
                    nextId += 1
                }
            }
            if depth < maxDepth, frame == nil || visible || role == "AXWindow" || role == "AXMenu" {
                for c in AX.children(el).reversed() { stack.append((c, depth + 1)) }
            }
        }
        return (out, refs)
    }
}
