// DisplayMap.swift (ClackCore): converts display-local points to global Quartz points.
//
// Calls: Foundation only.
// Needs: display frames from NSScreen / CGDisplay (wrapped by the app).
// Used by: Capture/ScreenCapture.swift (builds the map), Overlay/*, App/TurnController.swift,
//     Control/DriveSession.swift, ClackTests/CoreTests.swift. AppKit's flipped y uses
//     Displays.primaryHeight (Capture/Displays.swift).

import Foundation

/// Display-local (D, top-left, points) -> global Quartz (G, top-left of the primary display).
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

/// All displays, to find one by id or by a global point. Calls: nothing. Needs: nothing.
public struct DisplayMap: Sendable {
    public var displays: [DisplayGeometry]

    /// Calls: nothing. Needs: the display list.
    public init(displays: [DisplayGeometry]) { self.displays = displays }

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

}
