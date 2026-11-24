// StrokeClassifier.swift (SidekickCore): classifies mouse strokes drawn while talking.
//
// Calls: Foundation only.
// Needs: nothing else; same thresholds as brain/sidekick_brain/vision/strokes.py.
// Used by: App/TurnController.swift (sends turn.stroke), SidekickTests/CoreTests.swift.

import Foundation

/// Mirror of brain/sidekick_brain/vision/strokes.py for live rendering (BUILD.md 12).
public enum StrokeKind: String, Sendable { case point, circle, scribble, ignore }

/// A classified stroke: kind plus bounding box [x1, y1, x2, y2] in display points.
public struct ClassifiedStroke: Sendable, Equatable {
    public var kind: StrokeKind
    public var bbox: [Double]  // x1, y1, x2, y2
}

/// Pure stroke classification functions. Calls: Foundation. Needs: nothing.
public enum StrokeClassifier {
    /// Total length of a polyline of [x, y, ...] points. Calls: hypot. Needs: nothing.
    public static func pathLength(_ p: [[Double]]) -> Double {
        guard p.count > 1 else { return 0 }
        var l = 0.0
        for i in 0..<(p.count - 1) { l += hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]) }
        return l
    }

    /// Short path = point, closed and big = circle, long = scribble (padded), else ignore.
    /// Calls: pathLength. Needs: points in display points.
    public static func classify(_ points: [[Double]]) -> ClassifiedStroke {
        guard let last = points.last, let first = points.first else { return .init(kind: .ignore, bbox: [0, 0, 0, 0]) }
        let xs = points.map { $0[0] }, ys = points.map { $0[1] }
        let bb = [xs.min()!, ys.min()!, xs.max()!, ys.max()!]
        let len = pathLength(points)
        if len < 25 { return .init(kind: .point, bbox: [last[0], last[1], last[0], last[1]]) }
        let w = bb[2] - bb[0], h = bb[3] - bb[1]
        if hypot(last[0] - first[0], last[1] - first[1]) <= 40 && w > 30 && h > 30 {
            return .init(kind: .circle, bbox: bb)
        }
        if len > 60 { return .init(kind: .scribble, bbox: [bb[0] - 12, bb[1] - 12, bb[2] + 12, bb[3] + 12]) }
        return .init(kind: .ignore, bbox: bb)
    }

    /// Split [x, y, t_ms] samples wherever the mouse rested more than `pauseMs`.
    /// Calls: nothing. Needs: [x, y, t_ms] samples recorded while the chord is held.
    public static func splitOnPauses(_ pts: [[Double]], pauseMs: Double = 300) -> [[[Double]]] {
        var out: [[[Double]]] = []
        var cur: [[Double]] = []
        for p in pts {
            if let l = cur.last, p[2] - l[2] > pauseMs { out.append(cur); cur = [] }
            cur.append(p)
        }
        if !cur.isEmpty { out.append(cur) }
        return out
    }
}
