// FrameGrid.swift (ClackCore): what changed between two looks at the screen.
//
// Calls: nothing (pure arithmetic, unit tested).
// Needs: a small grey copy of each capture, made by Capture/ScreenReader.swift.
// Used by: Capture/ScreenReader.swift, which reads text only where the screen changed (10 to 45 ms) instead
//     of reading all of it again (about 250 ms), and waits for the screen to stop moving after a click.

import Foundation

/// A small grey copy of a screen capture. Calls: nothing. Needs: width * height pixels.
public struct FrameGrid: Equatable, Sendable {
    public let width: Int, height: Int
    public let pixels: [UInt8]
    /// Calls: nothing. Needs: one byte per pixel, row by row.
    public init(width: Int, height: Int, pixels: [UInt8]) { self.width = width; self.height = height; self.pixels = pixels }

    /// A box in fractions of the frame (0...1, top-left origin). Calls: nothing.
    public struct Box: Equatable, Sendable {
        public var x1: Double, y1: Double, x2: Double, y2: Double
        /// Calls: nothing. Needs: nothing.
        public init(x1: Double, y1: Double, x2: Double, y2: Double) { self.x1 = x1; self.y1 = y1; self.x2 = x2; self.y2 = y2 }
        public var area: Double { max(0, x2 - x1) * max(0, y2 - y1) }
        /// The smallest box around both. Calls: nothing.
        public func union(_ b: Box) -> Box { Box(x1: min(x1, b.x1), y1: min(y1, b.y1), x2: max(x2, b.x2), y2: max(y2, b.y2)) }
        /// Calls: nothing.
        public func touches(_ b: Box) -> Bool { x1 <= b.x2 && b.x1 <= x2 && y1 <= b.y2 && b.y1 <= y2 }
    }

    static let tile = 4            // pixels of the small copy
    static let threshold = 14      // grey levels a pixel must move by to count

    /// The tiles that differ, as (column, row); nil when the frames cannot be compared (another size).
    /// Calls: nothing.
    func changedTiles(from old: FrameGrid) -> [(Int, Int)]? {
        guard old.width == width, old.height == height, pixels.count == old.pixels.count else { return nil }
        let cols = (width + Self.tile - 1) / Self.tile
        var hit = [Bool](repeating: false, count: cols * ((height + Self.tile - 1) / Self.tile))
        pixels.withUnsafeBufferPointer { a in
            old.pixels.withUnsafeBufferPointer { b in
                for y in 0..<height {
                    for x in 0..<width where abs(Int(a[y * width + x]) - Int(b[y * width + x])) > Self.threshold {
                        hit[(y / Self.tile) * cols + x / Self.tile] = true
                    }
                }
            }
        }
        return hit.indices.filter { hit[$0] }.map { ($0 % cols, $0 / cols) }
    }

    private var cols: Int { (width + Self.tile - 1) / Self.tile }
    private var rows: Int { (height + Self.tile - 1) / Self.tile }

    /// Share of the frame that differs, 0...1 (1 when the frames cannot be compared). Calls: changedTiles.
    public func changedFraction(from old: FrameGrid) -> Double {
        guard let t = changedTiles(from: old) else { return 1 }
        return cols * rows == 0 ? 0 : Double(t.count) / Double(cols * rows)
    }

    /// The tiles that differ, numbered row by row; all of them when the frames cannot be compared (a display changed
    /// its size). Calls: changedTiles.
    public func changed(from old: FrameGrid) -> Set<Int> {
        guard let t = changedTiles(from: old) else { return Set(0..<(cols * rows)) }
        return Set(t.map { $0.1 * cols + $0.0 })
    }

    /// The numbers of the tiles a box covers, and the ones right around it. Calls: nothing. Needs: fractions of the frame.
    public func tiles(under b: Box) -> Set<Int> {
        guard cols > 0, rows > 0 else { return [] }
        let tw = Double(Self.tile) / Double(max(1, width)), th = Double(Self.tile) / Double(max(1, height))
        let c1 = max(0, Int(b.x1 / tw) - 1), c2 = min(cols - 1, Int(b.x2 / tw) + 1)
        let r1 = max(0, Int(b.y1 / th) - 1), r2 = min(rows - 1, Int(b.y2 / th) + 1)
        guard c1 <= c2, r1 <= r2 else { return [] }
        return Set((r1...r2).flatMap { r in (c1...c2).map { r * cols + $0 } })
    }

    /// The changed areas as at most `limit` boxes: neighbouring tiles joined, then the closest boxes merged.
    /// The whole frame when the frames cannot be compared. Calls: changedTiles.
    public func changedBoxes(from old: FrameGrid, limit: Int = 4) -> [Box] {
        guard let tiles = changedTiles(from: old) else { return [Box(x1: 0, y1: 0, x2: 1, y2: 1)] }
        let tw = Double(Self.tile) / Double(max(1, width)), th = Double(Self.tile) / Double(max(1, height))
        var boxes: [Box] = []
        for (c, r) in tiles {
            var b = Box(x1: Double(c) * tw, y1: Double(r) * th, x2: min(1, Double(c + 1) * tw), y2: min(1, Double(r + 1) * th))
            let near = Box(x1: b.x1 - 2 * tw, y1: b.y1 - 2 * th, x2: b.x2 + 2 * tw, y2: b.y2 + 2 * th)
            boxes.removeAll { if $0.touches(near) { b = b.union($0); return true } else { return false } }
            boxes.append(b)
        }
        while boxes.count > limit {  // merge the pair that adds the least area
            var best = (i: 0, j: 1, cost: Double.infinity)
            for i in boxes.indices {
                for j in boxes.indices where j > i {
                    let cost = boxes[i].union(boxes[j]).area - boxes[i].area - boxes[j].area
                    if cost < best.cost { best = (i, j, cost) }
                }
            }
            let u = boxes[best.i].union(boxes[best.j])
            boxes.remove(at: best.j); boxes.remove(at: best.i); boxes.append(u)
        }
        return boxes
    }
}

/// Keeping lines of text in step with a changed area. Calls: nothing. Needs: frames in display points.
public enum ScreenLines {
    /// Grow an area [x, y, w, h] to cover every line it touches, so a line is never read in half; `pad` points
    /// are added first. Calls: nothing.
    public static func grow(_ area: [Double], over lines: [ScreenTextItem], pad: Double, width: Double, height: Double) -> [Double] {
        var (x1, y1, x2, y2) = (area[0] - pad, area[1] - pad, area[0] + area[2] + pad, area[1] + area[3] + pad)
        for l in lines where l.frame.count == 4 && touches(l.frame, [x1, y1, x2 - x1, y2 - y1]) {
            x1 = min(x1, l.frame[0] - 2); y1 = min(y1, l.frame[1] - 2)
            x2 = max(x2, l.frame[0] + l.frame[2] + 2); y2 = max(y2, l.frame[1] + l.frame[3] + 2)
        }
        x1 = max(0, x1); y1 = max(0, y1); x2 = min(width, x2); y2 = min(height, y2)
        return [x1, y1, max(0, x2 - x1), max(0, y2 - y1)]
    }

    /// Do two [x, y, w, h] frames overlap? Calls: nothing.
    public static func touches(_ a: [Double], _ b: [Double]) -> Bool {
        a[0] < b[0] + b[2] && b[0] < a[0] + a[2] && a[1] < b[1] + b[3] && b[1] < a[1] + a[3]
    }

    /// The lines after an area was read again: old ones outside it, plus what is there now, top to bottom.
    /// Calls: touches.
    public static func replace(_ old: [ScreenTextItem], in areas: [[Double]], with fresh: [ScreenTextItem]) -> [ScreenTextItem] {
        (old.filter { l in !areas.contains { touches(l.frame, $0) } } + fresh)
            .sorted { ($0.frame[1], $0.frame[0]) < ($1.frame[1], $1.frame[0]) }
    }
}
