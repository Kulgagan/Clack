// AXSnapshot.swift: collects the frontmost window's Accessibility elements.
//
// Calls: AX helpers, AXUIElementCopyMultipleAttributeValues, ScreenParts (areas, rows, names; Core/ScreenParts.swift),
//     WebAccessibility (page elements of Chromium and Electron apps).
// Needs: Accessibility permission; the display geometry (Core/DisplayMap.swift).
// Used by: App/TurnController.swift (turn.ax_snapshot), Capture/ScreenReader.swift and
//     Control/DriveSession.swift (what can be clicked now, and the id -> element map for presses), App/MenuBarController.swift (eval capture).
//     The brain snaps points to these in brain/clack_brain/vision/snap.py.

import ApplicationServices
import AppKit
import ClackCore

/// What one walk found. `cut` says why it is not everything: "count", "time", "depth", or "no answer" when the app did not
/// answer at all; "" when it is. Calls: nothing.
struct AXTree: @unchecked Sendable {
    var elements: [AXElementInfo] = []
    var refs: [Int: AXUIElement] = [:]
    /// The parts of the window, in the order they were met (AXElementInfo.area counts from 1).
    var areas: [ScreenArea] = []
    /// Named things below the window's edge, out of sight ("AXButton Send").
    var below: [String] = []
    /// The web page in the window, if there is one.
    var page: AXUIElement?
    var cut = ""
}

/// Walks the frontmost app's focused window and its open menus: visible things only, frames in display-local points.
enum AXSnapshot {
    /// Roles worth reporting (interactive controls and short labels). Calls: nothing. Needs: nothing.
    static let keepRoles: Set<String> = [
        "AXButton", "AXMenuItem", "AXMenuBarItem", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXTextField",
        "AXTextArea", "AXTab", "AXLink", "AXRow", "AXCell", "AXImage", "AXStaticText", "AXComboBox", "AXSlider",
        "AXSwitch", "AXDisclosureTriangle", "AXMenuButton", "AXSearchField", "AXIncrementor", "AXColorWell",
        "AXSegmentedControl", "AXRadioGroup", "AXHeading",
        "AXWebArea",  // where the page is: the brain tells it apart from the browser around it
    ]
    private static let attrs = [kAXRoleAttribute, kAXSubroleAttribute, kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute,
                                kAXHelpAttribute, kAXPositionAttribute, kAXSizeAttribute, kAXEnabledAttribute, kAXChildrenAttribute,
                                kAXVisibleRowsAttribute, kAXVisibleChildrenAttribute] as [CFString]

    /// The window with the keyboard. An app that is busy (starting, loading, saving) does not answer in time: it is asked
    /// again, each time for longer, up to about a second in all. nil with `answered` false: it never did.
    /// Calls: AX.ask. Needs: the app element.
    static func window(of app: AXUIElement) -> (window: AXUIElement?, answered: Bool) {
        for wait in [0.1, 0.25, 0.6] as [Float] {
            AXUIElementSetMessagingTimeout(app, wait)
            let (v, e) = AX.ask(app, kAXFocusedWindowAttribute as String)
            if let v, CFGetTypeID(v) == AXUIElementGetTypeID() { return ((v as! AXUIElement), true) }
            if e == .cannotComplete { continue }
            // No focused window: some apps (Electron while it starts) still have a main one, or just windows.
            if let w = AX.element(app, kAXMainWindowAttribute as String) { return (w, true) }
            return ((AX.attr(app, kAXWindowsAttribute as String) as? [AXUIElement])?.first, true)
        }
        return (nil, false)
    }

    /// Depth-first walk of the focused window and open menus within the time and element limits; what was left out is in
    /// `cut`. Long lists are read by their visible rows: a mailbox with thousands of rows used to spend the whole budget on
    /// rows nobody can see. Calls: WebAccessibility.enable, window, AX, AXUIElementCopyMultipleAttributeValues.
    /// Needs: the target pid and display.
    static func capture(pid: pid_t, display: DisplayGeometry, budget: TimeInterval = 0.150,
                        maxElements: Int = 400, maxDepth: Int = 60) -> AXTree {
        var tree = AXTree()
        guard pid > 0 else { return tree }
        WebAccessibility.enable(pid: pid)
        let app = AXUIElementCreateApplication(pid)
        let (win, answered) = window(of: app)
        guard answered else { tree.cut = "no answer"; return tree }
        let start = ProcessInfo.processInfo.systemUptime  // the walk's budget starts once the app answers
        AXUIElementSetMessagingTimeout(app, 0.25)
        var roots: [AXUIElement] = []
        if let win { roots.append(win) }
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
        /// What an element inherits from what it is in. Calls: nothing.
        struct Place { var depth = 0; var area = 0; var row = 0; var parent = ""; var inRows = false }
        var stack: [(AXUIElement, Place)] = roots.map { ($0, Place()) }
        var nextId = 1, nextRow = 1
        var nameless: [Int] = []  // elements (by index) that need a hint
        let windowFrame = win.flatMap { AX.frame($0) }.map { [Double($0.minX), Double($0.minY), Double($0.width), Double($0.height)] }
        let bottom = roots.first.flatMap { AX.frame($0)?.maxY } ?? displayRect.maxY
        while let (el, inherited) = stack.popLast() {
            var place = inherited
            if ProcessInfo.processInfo.systemUptime - start > budget { tree.cut = "time"; break }
            if tree.elements.count >= maxElements { tree.cut = "count"; break }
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
                if AXValueGetValue(values[6] as! AXValue, .cgPoint, &p), AXValueGetValue(values[7] as! AXValue, .cgSize, &s) {
                    frame = CGRect(origin: p, size: s)
                }
            }
            if role == "AXWebArea", tree.page == nil { tree.page = el }
            let subrole = str(1), box = frame.map { [Double($0.minX), Double($0.minY), Double($0.width), Double($0.height)] }
            let modal = subrole.hasPrefix("AXApplication") ? AX.bool(el, "AXModal") ?? AX.bool(el, "AXIsModal") ?? false : false
            if let kind = ScreenParts.kind(role: role, subrole: subrole, parent: place.parent, frame: box, window: windowFrame, modal: modal), let f = frame,
               place.area == 0 || tree.areas[place.area - 1].kind != "dialog" || kind == "menu" {  // a dialog's own toolbar is still the dialog
                let v = f.intersection(displayRect)
                tree.areas.append(ScreenArea(kind: kind, name: String([str(2), str(3)].first { !$0.isEmpty } ?? ""), frame: v.isNull ? [0, 0, 0, 0] : [v.minX - display.x, v.minY - display.y, v.width, v.height]))
                place.area = tree.areas.count
            }
            if place.inRows { (place.row, nextRow) = (nextRow, nextRow + 1) }
            if let f = frame, f.minY >= bottom - 4, tree.below.count < 14, keepRoles.contains(role), role != "AXImage", role != "AXMenuItem" {
                let name = [str(2), str(3), str(4)].first { !$0.isEmpty } ?? ""
                if !name.isEmpty { tree.below.append("\(role) \(name.prefix(40))") }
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
                    var info = AXElementInfo(
                        id: nextId, role: role, subrole: subrole, title: title, description: desc, value: value, help: str(5),
                        frame: [clipped.minX - display.x, clipped.minY - display.y, clipped.width, clipped.height],
                        enabled: (values[8] as? NSNumber)?.boolValue ?? true)
                    (info.area, info.row) = (place.area > 0 ? place.area : nil, place.row > 0 ? place.row : nil)
                    if (title + desc + info.help).isEmpty, !["AXStaticText", "AXImage", "AXRow", "AXCell", "AXWebArea"].contains(role) { nameless.append(tree.elements.count) }
                    tree.elements.append(info)
                    tree.refs[nextId] = el
                    nextId += 1
                }
            }
            guard frame == nil || visible || role == "AXWindow" || role == "AXMenu" else { continue }
            let all = values[9] as? [AXUIElement] ?? []
            let seen = [values[10] as? [AXUIElement], values[11] as? [AXUIElement]].compactMap { $0 }.first { !$0.isEmpty && $0.count < all.count }
            if all.isEmpty { continue }
            if place.depth >= maxDepth { tree.cut = "depth"; continue }
            (place.depth, place.parent, place.inRows) = (place.depth + 1, role, ScreenParts.hasRows(role: role, subrole: subrole))
            for c in (all.count > 40 ? seen ?? all : all).reversed() { stack.append((c, place)) }
        }
        for i in nameless.prefix(60) where ProcessInfo.processInfo.systemUptime - start < budget + 0.1 {
            if let el = tree.refs[tree.elements[i].id] { tree.elements[i].hint = hint(el) }
        }
        return tree
    }

    /// What a control without a name could be called: the label that belongs to it, what stands in an empty field, else what the
    /// developer called it. nil when nothing says. Calls: AX, ScreenParts.name.
    private static func hint(_ el: AXUIElement) -> String? {
        if let label = AX.element(el, kAXTitleUIElementAttribute as String) {
            let s = [kAXValueAttribute, kAXTitleAttribute].map { AX.string(label, $0 as String) }.first { !$0.isEmpty } ?? ""
            if !s.isEmpty { return String(s.prefix(60)) }
        }
        let s = AX.string(el, kAXPlaceholderValueAttribute as String)
        if !s.isEmpty { return String(s.prefix(60)) }
        let classes = AX.attr(el, "AXDOMClassList") as? [String] ?? []
        for id in [AX.string(el, kAXIdentifierAttribute as String), AX.string(el, "AXDOMIdentifier")] + classes {
            let n = ScreenParts.name(fromIdentifier: id)
            if !n.isEmpty { return n }
        }
        return nil
    }
}
