// DriveSession.swift: does one thing on the Mac for the brain (drive.action), and runs the brake.
//
// Every click is checked at the last moment: the right app must be in front, and the control must still be there
// with the same name. If it moved, Clack follows it; if it is gone, nothing is clicked and the brain is told, so it
// looks again instead of hitting whatever took its place. The same if the window, the keyboard or the switch is another
// than the brain saw: the action before may have taken effect late. The screen just before each action is kept
// (ScreenReader.begin / ready), so the next look can tell what this one did.
//
// Calls: AXUIElementPerformAction (presses without moving the mouse), InputSynth (mouse and keyboard events),
//     AXSnapshot.capture and ScreenReader (finding a target again, the screen before an action), AppMenus.press, TextInserter.insert,
//     OverlayManager.buddy (flies ahead of each action), Displays.map.
// Needs: Accessibility permission; the id -> AXUIElement map of the brain's latest look at the screen;
//     drive.session / drive.action messages (brain/clack_brain/act.py).
// Used by: App/TurnController.swift (routes drive messages, physical mouse moves, Esc).

import AppKit
import ApplicationServices
import ClackCore

/// Drive mode (BUILD.md 17.4). The brake: Esc, the talk chord, or moving the mouse more than `slack` points.
final class DriveSession {
    private let overlay: OverlayManager
    private let reader: ScreenReader
    private(set) var active = false
    /// While a permission prompt is up the user has to reach it with the mouse, so moving it is not the brake.
    var paused = false { didSet { anchorMouse = active ? Displays.mouseGlobal() : nil } }
    private var anchorMouse: CGPoint?
    private var stop = StopFlag()
    var onKilled: ((String) -> Void)?
    var onResult: ((DriveResult) -> Void)?

    /// A nudged desk or a hand resting on the mouse moves it a little; taking over moves it more.
    static let slack: CGFloat = 25

    /// Calls: nothing. Needs: the OverlayManager (buddy cursor) and the screen reader.
    init(overlay: OverlayManager, reader: ScreenReader) { self.overlay = overlay; self.reader = reader }

    /// Arm or disarm the brake (drive.session). Calls: Displays.mouseGlobal. Needs: nothing.
    func setActive(_ on: Bool) {
        active = on
        if on { stop = StopFlag() } else { overlay.buddy.release() }
        anchorMouse = on ? Displays.mouseGlobal() : nil
    }

    /// The brake: the user moved the mouse. Calls: kill. Needs: EventTap.onPhysicalMouseMove.
    func physicalMouseMoved(to p: CGPoint) {
        guard active, !paused else { return }
        guard let a = anchorMouse else { anchorMouse = p; return }
        if hypot(p.x - a.x, p.y - a.y) > Self.slack { kill(reason: "mouse_moved") }
    }

    /// Stop driving, even halfway through typing or a drag: release keys and buttons, report drive.killed.
    /// Calls: StopFlag.set, InputSynth.releaseAll, BuddyPanel.release, onKilled. Needs: nothing.
    func kill(reason: String) {
        guard active else { return }
        active = false
        stop.set()
        InputSynth.releaseAll()
        overlay.buddy.release()
        onKilled?(reason)
    }

    /// Do one action and report drive.result. Calls: run, onResult. Needs: an active session.
    func perform(_ a: DriveAction, axRefs: [Int: AXUIElement]) {
        Task { @MainActor [weak self] in
            guard let self else { return }
            let r = await self.run(a, refs: axRefs)
            self.anchorMouse = Displays.mouseGlobal()  // Clack's own clicks moved the pointer
            self.onResult?(r)
        }
    }

    // MARK: - doing it

    /// The front app is still the one the brain looked at? nil if so, else the sentence for the brain.
    /// Calls: NSWorkspace. Needs: DriveAction.pid (0: not checked).
    private func wrongApp(_ a: DriveAction) -> String? {
        guard let want = a.pid, want > 0 else { return nil }
        let front = NSWorkspace.shared.frontmostApplication
        return front?.processIdentifier == want ? nil : "\(front?.localizedName ?? "another app") is in front now"
    }

    /// Calls: wrongApp, locate, pointer actions, type, AppMenus.press, InputSynth. Needs: nothing else.
    @MainActor private func run(_ a: DriveAction, refs: [Int: AXUIElement]) async -> DriveResult {
        func ok(_ m: String) -> DriveResult { DriveResult(requestId: a.requestId, ok: true, method: m) }
        func fail(_ e: String) -> DriveResult { DriveResult(requestId: a.requestId, ok: false, method: "", error: e) }
        guard active else { return fail("stopped") }
        if let w = wrongApp(a) { return fail(w) }
        guard let screen = Displays.geometry().first(where: { $0.id == a.displayId }) ?? AppWindow.display(pid: a.pid ?? 0) ?? Displays.forTurn() else { return fail("no display") }
        /// Right before doing it: keep the screen as it is now, and stop if it is not what the brain saw any more (the last
        /// action may only have taken effect now). Calls: ScreenReader.ready / stale.
        func changed(_ t: Target? = nil, typing: Bool = false) async -> Bool {
            await reader.ready(target: t?.element, at: t?.element.flatMap { AX.frame($0) } ?? t.map { CGRect(x: $0.point.x - 30, y: $0.point.y - 12, width: 60, height: 24) }, again: t != nil)
            return a.force == true ? false : await reader.stale(typing: typing, was: a.was)
        }
        let pointed = ["click", "press", "double_click", "right_click", "drag", "scroll"].contains(a.action)
        // The first picture is taken while the buddy is on its way.
        let first = Task { [reader] in await reader.begin(a.requestId, display: screen) }
        if !pointed { await first.value }
        switch a.action {
        case "type_text":
            if await changed(typing: true) { return fail("changed") }
            return await type(a, ok: ok, fail: fail)
        case "keys":  // pressed on the page or game itself: nothing there says "text field"
            guard let text = a.text, !text.isEmpty else { return fail("no keys") }
            if let el = AX.focusedElement(), AX.string(el, kAXSubroleAttribute as String) == (kAXSecureTextFieldSubrole as String) { return fail("password field") }
            if await changed(typing: true) { return fail("changed") }
            return await InputSynth.type(text, stop: stop, gap: 45_000_000) ? ok("event") : fail("stopped")
        case "key":
            if await changed(typing: true) { return fail("changed") }
            guard let combo = a.combo, InputSynth.key(combo) else { return fail("no such key") }
            return ok("event")
        case "menu":
            let path = (a.path ?? "").split(separator: ">").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
            if await changed() { return fail("changed") }
            if let e = await AppMenus.press(path, pid: a.pid ?? NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0) { return fail(e) }
            return ok("ax")
        case "scroll":
            var at = global(a.displayId, a.x, a.y)
            if a.label != nil || a.axId != nil, let t = await locate(a.from, refs) { at = t.point }
            guard let at else { return fail("nowhere to scroll") }
            if let c = covered(at, pid: a.pid) { return fail(c) }
            guard await lead(to: at) else { return fail("stopped") }
            await first.value
            _ = await changed(Target(point: at, element: nil, display: nil))
            await InputSynth.scroll(dx: a.dx ?? 0, dy: a.dy ?? 0, at: at, stop: stop)
            return ok("event")
        case "click", "press", "double_click", "right_click", "drag":
            guard var t = await locate(a.from, refs) else { return fail("it is not there any more") }
            guard await lead(to: t.point) else { return fail("stopped") }
            if let w = wrongApp(a) { return fail(w) }
            if let el = t.element, let f = AX.frame(el), f.width > 0 { t.point = Self.middle(f, on: t.display) }  // it may have moved during the flight
            if let c = covered(t.point, pid: a.pid) { return fail(c) }
            await first.value
            if a.action != "press" || t.element == nil {  // the pointer goes there before the picture is taken: what lights up under it is not the click's doing
                InputSynth.move(to: t.point)
                try? await Task.sleep(nanoseconds: 70_000_000)
            }
            if await changed(t) { return fail("changed") }
            guard active else { return fail("stopped") }
            if a.action == "drag" {
                guard let to = await locate(a.to, refs) else { return fail("the place to drop it is not there any more") }
                overlay.buddy.fly(toGlobal: to.point, label: nil, quick: true)
                return await InputSynth.drag(from: t.point, to: to.point, stop: stop) ? ok("event") : fail("stopped")
            }
            if a.action == "press", let el = t.element, Self.pressable.contains(a.role ?? "") {
                AXUIElementSetMessagingTimeout(el, 0.6)
                let e = AXUIElementPerformAction(el, kAXPressAction as CFString)
                // Opening a menu keeps the app busy until the menu closes, so it never answers: a click now would close it.
                if e == .success || (e == .cannotComplete && Self.opensMenu.contains(a.role ?? "")) { return ok("ax") }
            }
            switch a.action {
            case "double_click": InputSynth.click(at: t.point, count: 2)
            case "right_click": InputSynth.click(at: t.point, right: true)
            default: InputSynth.click(at: t.point)
            }
            return ok("event")
        default:
            return fail("unknown action \(a.action)")
        }
    }

    /// Controls Accessibility presses reliably. Rows, cells, links and plain text get a real click: many apps
    /// answer "success" to a press on those and do nothing.
    private static let pressable: Set<String> = ["AXButton", "AXCheckBox", "AXRadioButton", "AXPopUpButton", "AXMenuButton",
                                                 "AXMenuItem", "AXMenuBarItem", "AXDisclosureTriangle", "AXSwitch", "AXTab"]
    private static let opensMenu: Set<String> = ["AXPopUpButton", "AXMenuButton", "AXMenuBarItem"]

    /// Send the buddy ahead of the action; false if the user took over on the way. Calls: BuddyPanel.fly.
    @MainActor private func lead(to p: CGPoint) async -> Bool {
        let t = overlay.buddy.fly(toGlobal: p, label: nil, quick: true)
        try? await Task.sleep(nanoseconds: UInt64(t * 1_000_000_000))
        return active
    }

    /// Type into the focused field: never into a password field, and not when something that takes no text is
    /// focused. Calls: AX.focusedElement, InputSynth.type (short text, off the main thread so the brake works),
    /// TextInserter.insert (long text). Needs: nothing else.
    @MainActor private func type(_ a: DriveAction, ok: (String) -> DriveResult, fail: (String) -> DriveResult) async -> DriveResult {
        guard let text = a.text, !text.isEmpty else { return fail("no text") }
        let el = AX.focusedElement()
        if let el {
            if AX.string(el, kAXSubroleAttribute as String) == (kAXSecureTextFieldSubrole as String) { return fail("password field") }
            let role = AX.string(el, kAXRoleAttribute as String)
            if ["AXButton", "AXCheckBox", "AXRadioButton", "AXRow", "AXOutline", "AXTable", "AXList", "AXImage", "AXWindow", "AXMenuItem"].contains(role) {
                return fail("no text field is focused")
            }
        }
        if text.count > 80 {
            let r = TextInserter.insert(text, into: el)
            return r.ok ? ok(r.method) : fail(r.error ?? "could not insert the text")
        }
        return await InputSynth.type(text, stop: stop) ? ok("event") : fail("stopped")
    }

    // MARK: - finding the target

    /// Where an action is aimed: a display point, the element's id, role and name as the brain saw them.
    struct Aim { var displayId: UInt32?; var x: Double?; var y: Double?; var axId: Int?; var role: String?; var label: String? }
    /// A target found on the screen now.
    private struct Target { var point: CGPoint; var element: AXUIElement?; var display: DisplayGeometry? }

    /// Display-local point -> global. Calls: Displays.map.
    private func global(_ id: UInt32?, _ x: Double?, _ y: Double?) -> CGPoint? {
        guard let id, let x, let y, let g = Displays.map().toGlobal(displayId: id, x: x, y: y) else { return nil }
        return CGPoint(x: g.x, y: g.y)
    }

    /// The middle of the part of a frame that is on the display. Calls: nothing.
    private static func middle(_ f: CGRect, on d: DisplayGeometry?) -> CGPoint {
        let v = d.map { f.intersection(CGRect(x: $0.x, y: $0.y, width: $0.width, height: $0.height)) } ?? f
        return v.isNull || v.isEmpty ? CGPoint(x: f.midX, y: f.midY) : CGPoint(x: v.midX, y: v.midY)
    }

    /// Find what the brain meant, as it is now: the same element if its name still matches; else one with the
    /// same role and name nearby (the list was rebuilt); for text read off the screen, that text, where it was or
    /// wherever it went. nil when it is gone. Calls: AX, AXSnapshot.capture, ScreenReader.lines, LabelMatch.
    @MainActor private func locate(_ a: Aim, _ refs: [Int: AXUIElement]) async -> Target? {
        let display = Displays.geometry().first { $0.id == a.displayId }
        let expected = global(a.displayId, a.x, a.y)
        let label = a.label ?? ""
        if let id = a.axId {
            if let el = refs[id] {
                AXUIElementSetMessagingTimeout(el, 0.25)
                if let f = AX.frame(el), f.width > 0, f.height > 0 {
                    let now = Self.name(el)
                    let near = expected.map { hypot(f.midX - $0.x, f.midY - $0.y) < 12 } ?? true
                    if label.isEmpty ? near : (LabelMatch.same(now, label) || (now.isEmpty && near)) {
                        return Target(point: Self.middle(f, on: display), element: el, display: display)
                    }
                }
            }
            guard let display, !label.isEmpty else { return nil }
            let pid = NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0
            let tree = AXSnapshot.capture(pid: pid, display: display, budget: 0.5, maxElements: 1500)
            let hits = tree.elements.filter { $0.role == a.role && LabelMatch.same(Self.name($0), label) }
            guard let best = hits.min(by: { Self.far($0.frame, a) < Self.far($1.frame, a) }), let el = tree.refs[best.id] else { return nil }
            // Several with this name ("Delete" on every row) and none where it was: guessing would hit the wrong one.
            if hits.count > 1, Self.far(best.frame, a) > 40 { return nil }
            return Target(point: Self.middle(AX.frame(el) ?? .zero, on: display), element: el, display: display)
        }
        guard let expected, let display, let x = a.x, let y = a.y else { return nil }
        if label.isEmpty { return Target(point: expected, element: nil, display: display) }
        let w = max(160, Double(label.count) * 12)
        let here = await reader.lines(on: display, in: [x - w / 2 - 20, y - 24, w + 40, 48])
        var hit = here.first { LabelMatch.same($0.text, label) || LabelMatch.key($0.text).contains(LabelMatch.key(label)) }
        if hit == nil {
            let all = await reader.lines(on: display).filter { LabelMatch.same($0.text, label) }
            if all.count == 1 { hit = all[0] }
        }
        guard let f = hit?.frame else { return nil }
        // A longer line that contains the words: keep aiming at them, not at the line's middle.
        let inside = x >= f[0] && x <= f[0] + f[2]
        return global(display.id, inside ? x : f[0] + f[2] / 2, f[1] + f[3] / 2).map { Target(point: $0, element: nil, display: display) }
    }

    /// What an element is called, as the brain names it. Calls: AX.string.
    static func name(_ el: AXUIElement) -> String {
        for k in [kAXTitleAttribute, kAXDescriptionAttribute, kAXHelpAttribute, kAXValueAttribute] {
            let s = AX.string(el, k as String)
            if !s.isEmpty { return s }
        }
        return ""
    }
    /// The same for a snapshot's element. Calls: nothing.
    private static func name(_ e: AXElementInfo) -> String { [e.title, e.description, e.help, e.value].first { !$0.isEmpty } ?? "" }
    /// Distance from a frame's middle to where the brain saw it. Calls: nothing.
    private static func far(_ f: [Double], _ a: Aim) -> Double { hypot(f[0] + f[2] / 2 - (a.x ?? 0), f[1] + f[3] / 2 - (a.y ?? 0)) }

    /// Something of another app is on top at this point (a notification, a floating window): its name, else nil.
    /// Web pages belong to a helper process with no app of its own, so only real apps count.
    /// Calls: AXUIElementCopyElementAtPosition, NSRunningApplication. Needs: Accessibility.
    private func covered(_ p: CGPoint, pid: Int32?) -> String? {
        var el: AXUIElement?
        let sys = AX.systemWide
        AXUIElementSetMessagingTimeout(sys, 0.25)
        guard let pid, pid > 0, AXUIElementCopyElementAtPosition(sys, Float(p.x), Float(p.y), &el) == .success, let el else { return nil }
        let owner = AX.pid(el)
        guard owner != pid, let app = NSRunningApplication(processIdentifier: owner) else { return nil }
        let overlays = ["com.apple.notificationcenterui", "com.apple.controlcenter"]
        guard app.activationPolicy == .regular || overlays.contains(app.bundleIdentifier ?? "") else { return nil }
        return "\(app.localizedName ?? "another window") is covering it"
    }
}

private extension DriveAction {
    var from: DriveSession.Aim { .init(displayId: displayId, x: x, y: y, axId: axId, role: role, label: label) }
    var to: DriveSession.Aim { .init(displayId: displayId, x: toX, y: toY, axId: toAxId, role: toRole, label: toLabel) }
}
