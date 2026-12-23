// BubblePlace.swift (ClackCore): where a bubble goes and how long it stays.
//
// Calls: nothing.
// Needs: nothing.
// Used by: Overlay/BubblePanel.swift, App/TurnController.swift, ClackTests/BubblePlaceTests.swift.

import CoreGraphics
import Foundation

public enum BubblePlace {
    /// The top left corner of a bubble for a point (the caret or the mouse), in global coordinates from the top left: above the point, below
    /// it when there is no room, and always whole on the display the point is on. Calls: nothing.
    public static func origin(point p: CGPoint, size: CGSize, display d: CGRect, margin: CGFloat = 8) -> CGPoint {
        let menuBar: CGFloat = 30
        var y = p.y - size.height - 10
        if y < d.minY + menuBar { y = p.y + 28 }
        y = max(d.minY + menuBar, min(y, d.maxY - size.height - margin))
        return CGPoint(x: max(d.minX + margin, min(p.x, d.maxX - size.width - margin)), y: y)
    }

    /// Seconds to notice and read a text: about 200 words a minute, and never less than 4. Calls: nothing.
    public static func seconds(toRead text: String) -> TimeInterval {
        max(4, 1.5 + 0.3 * Double(text.split(separator: " ").count))
    }
}
