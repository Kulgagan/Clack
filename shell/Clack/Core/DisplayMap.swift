// DisplayMap.swift (SidekickCore): converts between display-local, global Quartz and
// AppKit coordinates.
//
// Calls: Foundation only.
// Needs: display frames from NSScreen / CGDisplay (wrapped by the app).
// Used by: Capture/ScreenCapture.swift (builds the map), Overlay/*, App/TurnController.swift,
//     Control/DriveSession.swift, SidekickTests/CoreTests.swift. The brain mirrors D->G in
//     brain/sidekick_brain/vision/coords.py.

import Foundation

/// Display-local (D, top-left, points) <-> global Quartz (G, top-left of the
/// primary display) <-> AppKit (A, bottom-left of the primary display).
/// BUILD.md 10.1. Pure; the app wraps NSScreen into `DisplayGeometry`.
public struct DisplayGeometry: Equatable, Sendable {
    public var id: UInt32
    /// Frame in global Quartz points: x, y (top-left), width, height.
    public var x: Double, y: Double, width: Double, height: Double
    public var scale: Double

    /// Calls: nothing. Needs: nothing.
    public init(id: UInt32, x: Double, y: Double, width: Double, height: Double, scale: Double) {
        self.id = id; self.x = x; self.y = y; self.width = width; self.height = height; self.scale = scale
    }

    /// True if a global point is on this display. Calls: nothing. Needs: nothing.
    public func contains(globalX gx: Double, globalY gy: Double) -> Bool {
        gx >= x && gx < x + width && gy >= y && gy < y + height
    }
}

/// All displays plus the primary display's height (for AppKit's flipped y). Calls: nothing. Needs: nothing.
public struct DisplayMap: Sendable {
    public var displays: [DisplayGeometry]
    /// Height of the primary display (the one at global origin) in points.
    public var primaryHeight: Double

    /// Calls: nothing. Needs: the display list (the primary display sits at global 0,0).
    public init(displays: [DisplayGeometry]) {
        self.displays = displays
        let primary = displays.first(where: { $0.x == 0 && $0.y == 0 }) ?? displays.first
        self.primaryHeight = primary?.height ?? 0
    }

    /// Display by id. Calls: nothing. Needs: nothing.
    public func display(id: UInt32) -> DisplayGeometry? { displays.first { $0.id == id } }

    /// Display containing a global point (first display if none). Calls: DisplayGeometry.contains. Needs: nothing.
    public func display(atGlobalX gx: Double, y gy: Double) -> DisplayGeometry? {
        displays.first { $0.contains(globalX: gx, globalY: gy) } ?? displays.first
    }

    // D -> G
    /// Display-local point -> global Quartz point, clamped to the display. Calls: display(id:). Needs: nothing.
    public func toGlobal(displayId: UInt32, x xd: Double, y yd: Double) -> (x: Double, y: Double)? {
        guard let d = display(id: displayId) else { return nil }
        let cx = min(max(xd, 0), d.width), cy = min(max(yd, 0), d.height)
        return (d.x + cx, d.y + cy)
    }

    // G -> D
    /// Global Quartz point -> display-local point. Calls: display(id:). Needs: nothing.
    public func toDisplay(displayId: UInt32, globalX gx: Double, globalY gy: Double) -> (x: Double, y: Double)? {
        guard let d = display(id: displayId) else { return nil }
        return (gx - d.x, gy - d.y)
    }

    // G -> A
    /// Global Quartz (top-left origin) -> AppKit (bottom-left origin). Calls: nothing. Needs: nothing.
    public func globalToAppKit(x gx: Double, y gy: Double) -> (x: Double, y: Double) { (gx, primaryHeight - gy) }

    // A -> G
    /// AppKit -> global Quartz. Calls: nothing. Needs: nothing.
    public func appKitToGlobal(x ax: Double, y ay: Double) -> (x: Double, y: Double) { (ax, primaryHeight - ay) }

    /// D rect (top-left origin) -> AppKit rect origin (bottom-left) for windows.
    /// Calls: toGlobal, globalToAppKit. Needs: nothing.
    public func displayRectToAppKit(displayId: UInt32, x: Double, y: Double, width: Double, height: Double) -> (x: Double, y: Double, width: Double, height: Double)? {
        guard let g = toGlobal(displayId: displayId, x: x, y: y) else { return nil }
        let a = globalToAppKit(x: g.x, y: g.y + height)
        return (a.x, a.y, width, height)
    }
}
