// DriveSession.swift: executes the agent's drive.action requests and runs the kill switch.
//
// Calls: AXUIElementPerformAction / AXUIElementSetAttributeValue (preferred, no cursor
//     movement), InputSynth (CGEvent fallback), AX.frame / isSettable, OverlayManager.buddy
//     (flies ahead of each action), Displays.map (display -> global points).
// Needs: Accessibility permission; the id -> AXUIElement map from the latest AXSnapshot;
//     drive.session / drive.action messages from the brain (brain/sidekick_brain/agents/loop.py).
// Used by: App/TurnController.swift (routes drive messages, physical mouse moves, Esc).

import AppKit
import ApplicationServices
import SidekickCore

/// Phase 6 drive mode (BUILD.md 17.4). Prefers AX actions (no cursor movement);
/// falls back to synthetic CGEvents marked with eventSourceUserData = 0x51DE.
/// Kill switch: Esc, physical mouse movement over 5 pt, or the talk chord.
final class DriveSession {
    private let overlay: OverlayManager
    private(set) var active = false
    private var anchorMouse: CGPoint?
    var onKilled: ((String) -> Void)?
    var onResult: ((DriveResult) -> Void)?

    /// Calls: nothing. Needs: the OverlayManager (buddy cursor).
    init(overlay: OverlayManager) { self.overlay = overlay }

    /// Arm or disarm drive mode (drive.session); remembers the mouse position for the kill switch. Calls: Displays.mouseGlobal. Needs: nothing.
    func setActive(_ on: Bool) {
        active = on
        anchorMouse = on ? Displays.mouseGlobal() : nil
    }

    /// Kill switch: physical mouse movement over 5 pt stops the session. Calls: kill. Needs: EventTap.onPhysicalMouseMove.
    func physicalMouseMoved(to p: CGPoint) {
        guard active else { return }
        guard let a = anchorMouse else { anchorMouse = p; return }
        if hypot(p.x - a.x, p.y - a.y) > 5 { kill(reason: "mouse_moved") }
    }

    /// Stop driving: release held keys, release the buddy, report drive.killed.
    /// Calls: InputSynth.releaseAll, BuddyPanel.release, onKilled. Needs: nothing.
    func kill(reason: String) {
        guard active else { return }
        active = false
        InputSynth.releaseAll()
        overlay.buddy.release()
        onKilled?(reason)
    }

    /// Resolve the target (trusting an AX element only if it is still where the agent saw it),
    /// fly the buddy there, then execute after 0.45 s and report drive.result.
    /// Calls: Displays.map().toGlobal, AX.frame, BuddyPanel.fly, execute, onResult.
    /// Needs: an active session and the AX element map.
    func perform(_ a: DriveAction, axRefs: [Int: AXUIElement]) {
        guard active else {
            onResult?(DriveResult(requestId: a.requestId, ok: false, method: "", error: "drive mode is off"))
            return
        }
        var target: CGPoint?
        if let did = a.displayId, let x = a.x, let y = a.y, let g = Displays.map().toGlobal(displayId: did, x: x, y: y) {
            target = CGPoint(x: g.x, y: g.y)
        }
        var el = a.axId.flatMap { axRefs[$0] }
        // The id refers to the shell's latest AX snapshot. If that snapshot changed since the
        // agent looked (for example a talk turn ran), only trust the element if it is still
        // where the agent expects it; otherwise fall back to the point.
        if let e = el, let t = target, let f = AX.frame(e), hypot(f.midX - t.x, f.midY - t.y) > 8 { el = nil }
        if let el, target == nil, let f = AX.frame(el) { target = CGPoint(x: f.midX, y: f.midY) }
        // The buddy visibly leads each action.
        if let target { overlay.buddy.fly(toGlobal: target, label: nil) }
        let delay: TimeInterval = target == nil ? 0 : 0.45
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
            guard let self, self.active else { return }
            let r = self.execute(a, element: el, at: target)
            self.anchorMouse = Displays.mouseGlobal()  // our own synthetic moves are not "physical"
            self.onResult?(r)
        }
    }

    /// Do the action: AX press / set value / insert text when possible, otherwise CGEvents.
    /// Calls: AXUIElementPerformAction, AXUIElementSetAttributeValue, AX.isSettable,
    ///     InputSynth.click / type / key / scroll / move. Needs: nothing else.
    private func execute(_ a: DriveAction, element: AXUIElement?, at p: CGPoint?) -> DriveResult {
        /// Success result. Calls: nothing. Needs: nothing.
        func ok(_ m: String) -> DriveResult { DriveResult(requestId: a.requestId, ok: true, method: m) }
        /// Failure result. Calls: nothing. Needs: nothing.
        func fail(_ e: String) -> DriveResult { DriveResult(requestId: a.requestId, ok: false, method: "", error: e) }
        switch a.action {
        case "press", "click":
            if let el = element, AXUIElementPerformAction(el, kAXPressAction as CFString) == .success { return ok("ax") }
            guard let p else { return fail("no target") }
            InputSynth.click(at: p)
            return ok("event")
        case "set_value":
            guard let el = element, let text = a.text else { return fail("no element or text") }
            return AXUIElementSetAttributeValue(el, kAXValueAttribute as CFString, text as CFTypeRef) == .success ? ok("ax") : fail("set value failed")
        case "type_text":
            guard let text = a.text else { return fail("no text") }
            if let el = element, AX.isSettable(el, kAXSelectedTextAttribute as String),
               AXUIElementSetAttributeValue(el, kAXSelectedTextAttribute as CFString, text as CFTypeRef) == .success { return ok("ax") }
            InputSynth.type(text)
            return ok("event")
        case "key":
            guard let combo = a.combo, InputSynth.key(combo) else { return fail("bad key combo") }
            return ok("event")
        case "scroll":
            InputSynth.scroll(dx: a.dx ?? 0, dy: a.dy ?? 0, at: p)
            return ok("event")
        case "move":
            guard let p else { return fail("no target") }
            InputSynth.move(to: p)
            return ok("event")
        default:
            return fail("unknown action \(a.action)")
        }
    }
}
