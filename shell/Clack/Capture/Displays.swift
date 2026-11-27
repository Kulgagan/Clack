// Displays.swift: the connected displays, the mouse, and the coordinate facts every window needs.
//
// Calls: NSScreen / CGDisplayBounds (geometry), CGEvent (mouse location), ClackCore.DisplayMap.
// Needs: nothing.
// Used by: App/ (turns, hello, eval capture), Overlay/ (panels and the buddy), Control/DriveSession.swift,
//     Capture/ScreenCapture.swift.

import AppKit
import CoreGraphics
import ClackCore

/// NSScreen <-> DisplayGeometry helpers.
/// Calls: NSScreen, CoreGraphics. Needs: nothing.
enum Displays {
    /// CGDirectDisplayID of an NSScreen. Calls: NSScreen.deviceDescription. Needs: nothing.
    static func id(of screen: NSScreen) -> UInt32 {
        (screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value ?? CGMainDisplayID()
    }

    /// All displays with frames in global Quartz coordinates (top-left origin).
    /// Calls: NSScreen.screens, CGDisplayBounds. Needs: nothing.
    static func geometry() -> [DisplayGeometry] {
        NSScreen.screens.map { s in
            let id = id(of: s)
            let b = CGDisplayBounds(id)
            return DisplayGeometry(id: id, x: b.origin.x, y: b.origin.y, width: b.width, height: b.height, scale: s.backingScaleFactor)
        }
    }

    /// A DisplayMap of the current displays. Calls: geometry. Needs: nothing.
    static func map() -> DisplayMap { DisplayMap(displays: geometry()) }

    /// Displays in protocol form (sent in hello). Calls: geometry. Needs: Core/Messages.swift.
    static func info() -> [DisplayInfo] {
        geometry().map { DisplayInfo(id: $0.id, frameGlobal: [$0.x, $0.y, $0.width, $0.height], scale: $0.scale) }
    }

    /// Mouse location in global Quartz points.
    /// Calls: CGEvent(source:).location. Needs: nothing.
    static func mouseGlobal() -> CGPoint {
        CGEvent(source: nil)?.location ?? .zero
    }

    /// The display a new turn uses: the one under the mouse, else the first; nil for the moment there is no
    /// screen at all (lid closing with no external monitor), when callers start nothing.
    /// Calls: displayUnderMouse, geometry. Needs: nothing.
    static func forTurn() -> DisplayGeometry? { displayUnderMouse() ?? geometry().first }

    /// The display under the mouse (the one Clack captures). Calls: mouseGlobal, map. Needs: nothing.
    static func displayUnderMouse() -> DisplayGeometry? {
        let p = mouseGlobal()
        return map().display(atGlobalX: p.x, y: p.y)
    }

    /// Height of the primary display in points: AppKit's y runs up from its bottom edge, Quartz's down
    /// from its top, so a window at global Quartz y sits at AppKit y = primaryHeight - y - its height.
    /// Calls: CGDisplayBounds. Needs: nothing.
    static var primaryHeight: CGFloat { CGDisplayBounds(CGMainDisplayID()).height }
}

/// Protocol forms of the shell's own types, for the messages that carry them.
extension TurnDisplay {
    /// A display's id, size in points and scale. Calls: nothing. Needs: nothing.
    init(_ d: DisplayGeometry) { self.init(id: d.id, sizePt: [d.width, d.height], scale: d.scale) }
}

extension FrontApp {
    /// An app's bundle id, name and pid ("" and 0 when there is none). Calls: nothing. Needs: nothing.
    init(_ app: NSRunningApplication?) {
        self.init(bundleId: app?.bundleIdentifier ?? "", name: app?.localizedName ?? "", pid: app?.processIdentifier ?? 0)
    }
}
