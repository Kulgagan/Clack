// BuddyPanel.swift: the floating panel that carries the buddy cursor.
//
// Calls: BuddyCursorView (drawing and states), FlippedView (Overlay/OverlayPanel.swift),
//     Displays.mouseGlobal, CGDisplayBounds, a 60 Hz Timer.
// Needs: nothing else; the panel is click-through, on all Spaces, and hidden from Clack's own screenshot
//     (other recorders see it per RecordingVisibility).
// Used by: Overlay/OverlayManager.swift (overlay.point flights, states), Control/DriveSession.swift.

import AppKit
import ClackCore

/// A small click-through panel that carries the buddy cursor anywhere on any
/// display. It follows the real cursor at (+18, +18) pt with a spring and flies
/// along a curved path (0.35 to 0.7 s, ease-in-out) to targets (BUILD.md 13.2).
final class BuddyPanel: NSPanel {
    let view: BuddyCursorView
    // The tip sits 48 pt inside the panel so the speaking glow (about 40 pt around the arrow)
    // is never cut off by the panel edge; the panel is click-through, so the margin costs nothing.
    static let tipInset = CGPoint(x: 48, y: 48)
    static let size = CGSize(width: 360, height: 112)

    private var timer: Timer?
    private var pos = CGPoint.zero  // tip position, global Quartz points
    private var flight: (from: CGPoint, ctrl: CGPoint, to: CGPoint, start: TimeInterval, duration: TimeInterval)?
    private var parkedAt: CGPoint?
    var onArrive: (() -> Void)?

    /// The shortest time the buddy rests on a point before a queued visit moves it on.
    static let dwell: TimeInterval = 1.0
    private var visits: [(target: CGPoint, label: String?)] = []  // waiting their turn (visit)
    private var restUntil: TimeInterval = 0                        // a queued visit may leave after this

    /// Create the panel at the mouse and start the 60 Hz follow/flight timer. Calls: BuddyCursorView, Timer. Needs: nothing.
    init() {
        view = BuddyCursorView(frame: NSRect(origin: Self.tipInset, size: CGSize(width: 290, height: 52)))
        super.init(contentRect: NSRect(origin: .zero, size: Self.size), styleMask: [.borderless, .nonactivatingPanel],
                   backing: .buffered, defer: false)
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        level = .screenSaver
        ignoresMouseEvents = true
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        sharingType = RecordingVisibility.sharingType
        isReleasedWhenClosed = false
        let c = FlippedView(frame: NSRect(origin: .zero, size: Self.size))
        c.wantsLayer = true
        c.addSubview(view)
        contentView = c
        let m = Displays.mouseGlobal()
        pos = CGPoint(x: m.x + 18, y: m.y + 18)
        place()
        orderFrontRegardless()
        timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60, repeats: true) { [weak self] _ in self?.step() }
        RunLoop.main.add(timer!, forMode: .common)
    }

    /// Never takes keyboard focus. Calls: nothing. Needs: nothing.
    override var canBecomeKey: Bool { false }

    /// True while flying to or parked at a target. Calls: nothing. Needs: nothing.
    var isParked: Bool { parkedAt != nil || flight != nil }

    /// Fly the tip to a global point now and stay there until `release()`; drops any queued visits.
    /// Curved Bezier flight, 0.35 to 0.7 s depending on distance; the label shows on arrival.
    /// Calls: startFlight. Needs: a global Quartz point.
    /// `quick`: the short hop ahead of a click (0.14 to 0.32 s). Returns how long the flight takes.
    @discardableResult
    func fly(toGlobal target: CGPoint, label: String?, quick: Bool = false) -> TimeInterval {
        visits.removeAll()
        return startFlight(to: target, label: label, quick: quick)
    }

    /// Fly to a point the reply is talking about, one stop of an explanation. If the buddy is still
    /// on its way to the previous stop, or reached it under `dwell` ago, this one waits its turn, so
    /// two points close together are both seen instead of the second cancelling the first.
    /// Calls: startFlight (now, or later from step). Needs: a global Quartz point.
    func visit(toGlobal target: CGPoint, label: String?) {
        let now = ProcessInfo.processInfo.systemUptime
        if parkedAt != nil && (flight != nil || now < restUntil || !visits.isEmpty) {
            visits.append((target, label))
        } else {
            startFlight(to: target, label: label)
        }
    }

    /// Start the curved flight to a target and park there. Calls: BuddyCursorView.showLabel. Needs: nothing.
    @discardableResult
    private func startFlight(to target: CGPoint, label: String?, quick: Bool = false) -> TimeInterval {
        let dist = hypot(target.x - pos.x, target.y - pos.y)
        let duration = TimeInterval(quick ? min(0.32, 0.14 + dist / 5000) : min(0.7, max(0.35, 0.35 + dist / 2400)))
        let dx = target.x - pos.x, dy = target.y - pos.y
        let n = CGPoint(x: -dy / max(dist, 1), y: dx / max(dist, 1))
        let bend = min(140, dist * 0.22)
        let ctrl = CGPoint(x: pos.x + dx / 2 + n.x * bend, y: pos.y + dy / 2 + n.y * bend)
        flight = (pos, ctrl, target, ProcessInfo.processInfo.systemUptime, duration)
        parkedAt = target
        view.showLabel(nil)
        pendingLabel = label
        return duration
    }

    private var pendingLabel: String?

    /// Return to following the cursor.
    /// Calls: Displays.mouseGlobal, BuddyCursorView.showLabel. Needs: nothing.
    func release() {
        visits.removeAll()
        guard parkedAt != nil else { return }
        parkedAt = nil
        view.showLabel(nil)
        let m = Displays.mouseGlobal()
        let target = CGPoint(x: m.x + 18, y: m.y + 18)
        let dist = hypot(target.x - pos.x, target.y - pos.y)
        let dx = target.x - pos.x, dy = target.y - pos.y
        let n = CGPoint(x: -dy / max(dist, 1), y: dx / max(dist, 1))
        let ctrl = CGPoint(x: pos.x + dx / 2 + n.x * min(100, dist * 0.2), y: pos.y + dy / 2 + n.y * min(100, dist * 0.2))
        flight = (pos, ctrl, target, ProcessInfo.processInfo.systemUptime, TimeInterval(min(0.6, max(0.3, 0.3 + dist / 2400))))
    }

    /// One animation frame: advance the flight (ease-in-out), leave for the next queued visit once
    /// rested, or spring toward the cursor. Calls: place, startFlight, onArrive. Needs: nothing.
    private func step() {
        let now = ProcessInfo.processInfo.systemUptime
        if flight == nil, parkedAt != nil, now >= restUntil, !visits.isEmpty {
            let v = visits.removeFirst()
            startFlight(to: v.target, label: v.label)
        }
        if let f = flight {
            let k = min(1, (now - f.start) / f.duration)
            let e = k < 0.5 ? 2 * k * k : 1 - pow(-2 * k + 2, 2) / 2
            let a = 1 - e
            pos = CGPoint(x: a * a * f.from.x + 2 * a * e * f.ctrl.x + e * e * f.to.x,
                          y: a * a * f.from.y + 2 * a * e * f.ctrl.y + e * e * f.to.y)
            if k >= 1 {
                flight = nil
                if parkedAt != nil {
                    restUntil = now + Self.dwell
                    view.showLabel(pendingLabel)
                    onArrive?()
                }
            }
        } else if parkedAt == nil {
            let m = Displays.mouseGlobal()
            let target = CGPoint(x: m.x + 18, y: m.y + 18)
            pos.x += (target.x - pos.x) * 0.28
            pos.y += (target.y - pos.y) * 0.28
        }
        place()
    }

    /// Move the window so the tip sits at `pos` (Quartz -> AppKit coordinates). Calls: CGDisplayBounds, setFrameOrigin. Needs: nothing.
    private func place() {
        // global Quartz (top-left) -> AppKit window origin (bottom-left)
        let primaryH = Displays.primaryHeight
        let topLeft = CGPoint(x: pos.x - Self.tipInset.x, y: pos.y - Self.tipInset.y)
        setFrameOrigin(NSPoint(x: topLeft.x, y: primaryH - topLeft.y - Self.size.height))
    }
}
