import AppKit
import CoreGraphics
import ImageIO
import ScreenCaptureKit
import SidekickCore
import UniformTypeIdentifiers

/// NSScreen <-> DisplayGeometry helpers.
enum Displays {
    static func id(of screen: NSScreen) -> UInt32 {
        (screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value ?? CGMainDisplayID()
    }

    /// All displays with frames in global Quartz coordinates (top-left origin).
    static func geometry() -> [DisplayGeometry] {
        NSScreen.screens.map { s in
            let id = id(of: s)
            let b = CGDisplayBounds(id)
            return DisplayGeometry(id: id, x: b.origin.x, y: b.origin.y, width: b.width, height: b.height, scale: s.backingScaleFactor)
        }
    }

    static func map() -> DisplayMap { DisplayMap(displays: geometry()) }

    static func info() -> [DisplayInfo] {
        geometry().map { DisplayInfo(id: $0.id, frameGlobal: [$0.x, $0.y, $0.width, $0.height], scale: $0.scale) }
    }

    /// Mouse location in global Quartz points.
    static func mouseGlobal() -> CGPoint {
        CGEvent(source: nil)?.location ?? .zero
    }

    static func displayUnderMouse() -> DisplayGeometry? {
        let p = mouseGlobal()
        return map().display(atGlobalX: p.x, y: p.y)
    }

    static func screen(for id: UInt32) -> NSScreen? { NSScreen.screens.first { Self.id(of: $0) == id } }
}

/// ScreenCaptureKit screenshot of one display, excluding all of Sidekick's windows (BUILD.md 10.2).
enum ScreenCapture {
    struct Shot {
        let jpeg: Data
        let wPx: Int
        let hPx: Int
        let cgImage: CGImage
    }

    enum CaptureError: Error { case noDisplay, denied(String), encode }

    static func capture(displayId: UInt32, quality: Double = 0.85) async throws -> Shot {
        let content: SCShareableContent
        do {
            content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        } catch {
            throw CaptureError.denied(error.localizedDescription)
        }
        guard let display = content.displays.first(where: { $0.displayID == displayId }) ?? content.displays.first else {
            throw CaptureError.noDisplay
        }
        let me = Bundle.main.bundleIdentifier
        let myPID = ProcessInfo.processInfo.processIdentifier
        let ownApps = content.applications.filter { $0.processID == myPID || ($0.bundleIdentifier == me && me != nil) }
        let filter = SCContentFilter(display: display, excludingApplications: ownApps, exceptingWindows: [])
        let cfg = SCStreamConfiguration()
        let scale = Double(NSScreen.screens.first { Displays.id(of: $0) == display.displayID }?.backingScaleFactor ?? 2.0)
        cfg.width = Int(Double(display.width) * scale)
        cfg.height = Int(Double(display.height) * scale)
        cfg.showsCursor = true
        cfg.capturesAudio = false
        let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: cfg)
        guard let jpeg = encodeJPEG(image, quality: quality) else { throw CaptureError.encode }
        return Shot(jpeg: jpeg, wPx: image.width, hPx: image.height, cgImage: image)
    }

    static func encodeJPEG(_ image: CGImage, quality: Double) -> Data? {
        let data = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil) else { return nil }
        CGImageDestinationAddImage(dest, image, [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary)
        guard CGImageDestinationFinalize(dest) else { return nil }
        return data as Data
    }
}
