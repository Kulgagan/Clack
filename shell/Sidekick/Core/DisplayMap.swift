import Foundation

/// Display-local (D, top-left, points) <-> global Quartz (G, top-left of the
/// primary display) <-> AppKit (A, bottom-left of the primary display).
/// BUILD.md 10.1. Pure; the app wraps NSScreen into `DisplayGeometry`.
public struct DisplayGeometry: Equatable, Sendable {
    public var id: UInt32
    /// Frame in global Quartz points: x, y (top-left), width, height.
    public var x: Double, y: Double, width: Double, height: Double
    public var scale: Double

    public init(id: UInt32, x: Double, y: Double, width: Double, height: Double, scale: Double) {
        self.id = id; self.x = x; self.y = y; self.width = width; self.height = height; self.scale = scale
    }

    public func contains(globalX gx: Double, globalY gy: Double) -> Bool {
        gx >= x && gx < x + width && gy >= y && gy < y + height
    }
}

public struct DisplayMap: Sendable {
    public var displays: [DisplayGeometry]
    /// Height of the primary display (the one at global origin) in points.
    public var primaryHeight: Double

    public init(displays: [DisplayGeometry]) {
        self.displays = displays
        let primary = displays.first(where: { $0.x == 0 && $0.y == 0 }) ?? displays.first
        self.primaryHeight = primary?.height ?? 0
    }

    public func display(id: UInt32) -> DisplayGeometry? { displays.first { $0.id == id } }

    public func display(atGlobalX gx: Double, y gy: Double) -> DisplayGeometry? {
        displays.first { $0.contains(globalX: gx, globalY: gy) } ?? displays.first
    }

    // D -> G
    public func toGlobal(displayId: UInt32, x xd: Double, y yd: Double) -> (x: Double, y: Double)? {
        guard let d = display(id: displayId) else { return nil }
        let cx = min(max(xd, 0), d.width), cy = min(max(yd, 0), d.height)
        return (d.x + cx, d.y + cy)
    }

    // G -> D
    public func toDisplay(displayId: UInt32, globalX gx: Double, globalY gy: Double) -> (x: Double, y: Double)? {
        guard let d = display(id: displayId) else { return nil }
        return (gx - d.x, gy - d.y)
    }

    // G -> A
    public func globalToAppKit(x gx: Double, y gy: Double) -> (x: Double, y: Double) { (gx, primaryHeight - gy) }

    // A -> G
    public func appKitToGlobal(x ax: Double, y ay: Double) -> (x: Double, y: Double) { (ax, primaryHeight - ay) }

    /// D rect (top-left origin) -> AppKit rect origin (bottom-left) for windows.
    public func displayRectToAppKit(displayId: UInt32, x: Double, y: Double, width: Double, height: Double) -> (x: Double, y: Double, width: Double, height: Double)? {
        guard let g = toGlobal(displayId: displayId, x: x, y: y) else { return nil }
        let a = globalToAppKit(x: g.x, y: g.y + height)
        return (a.x, a.y, width, height)
    }
}
