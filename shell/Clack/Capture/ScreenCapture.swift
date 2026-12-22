// ScreenCapture.swift: the per-turn screenshot.
//
// Calls: ScreenCaptureKit (SCShareableContent, SCContentFilter, SCScreenshotManager),
//     ImageIO (JPEG encoding), Displays.id (Capture/Displays.swift, for the backing scale).
// Needs: Screen Recording permission; macOS 14.2+ for SCScreenshotManager.
// Used by: App/TurnController.swift (turn.screenshot), App/MenuBarController.swift
//     (Debug > Capture eval sample), Capture/ScreenReader.swift (grab).

import AppKit
import ImageIO
import ScreenCaptureKit
import ClackCore
import UniformTypeIdentifiers
import os

/// ScreenCaptureKit screenshot of one display, excluding all of Clack's windows (BUILD.md 10.2).
/// Calls: ScreenCaptureKit, ImageIO. Needs: Screen Recording permission.
enum ScreenCapture {
    /// A captured screenshot: JPEG bytes, pixel size and the CGImage.
    struct Shot {
        let jpeg: Data
        let wPx: Int
        let hPx: Int
        let cgImage: CGImage

        /// The screenshot as it goes to the brain (base64 JPEG and its pixel size). Calls: nothing. Needs: nothing.
        var message: ScreenImage { ScreenImage(jpegB64: jpeg.base64EncodedString(), wPx: wPx, hPx: hPx) }
    }

    /// Capture failures: no display, permission denied, JPEG encoding failed.
    enum CaptureError: Error { case noDisplay, denied(String), encode }

    /// Capture one display at native resolution with the cursor, excluding Clack's own windows.
    /// Calls: SCShareableContent, SCContentFilter, SCScreenshotManager.captureImage, encodeJPEG.
    /// Needs: Screen Recording permission.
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

    /// The last filter and when it was made: listing the windows takes 20 to 40 ms, too long before every look.
    private static let kept = OSAllocatedUnfairLock<(id: UInt32, at: TimeInterval, filter: SCContentFilter)?>(uncheckedState: nil)

    /// One display as an image, without Clack's own windows or the pointer, for reading its text: about 35 ms.
    /// At most 1.5 pixels per point (Vision reads that as well as full Retina, faster).
    /// Calls: SCShareableContent, SCScreenshotManager.captureImage. Needs: Screen Recording permission.
    static func grab(_ d: DisplayGeometry) async throws -> CGImage {
        let now = ProcessInfo.processInfo.systemUptime
        var filter = kept.withLockUnchecked { k in k.flatMap { $0.id == d.id && now - $0.at < 20 ? $0.filter : nil } }
        if filter == nil {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            guard let display = content.displays.first(where: { $0.displayID == d.id }) else { throw CaptureError.noDisplay }
            let own = content.applications.filter { $0.processID == ProcessInfo.processInfo.processIdentifier }
            let f = SCContentFilter(display: display, excludingApplications: own, exceptingWindows: [])
            kept.withLockUnchecked { $0 = (d.id, now, f) }
            filter = f
        }
        let cfg = SCStreamConfiguration()
        let scale = min(1.5, max(1, d.scale))
        cfg.width = Int(d.width * scale)
        cfg.height = Int(d.height * scale)
        cfg.showsCursor = false
        cfg.capturesAudio = false
        return try await SCScreenshotManager.captureImage(contentFilter: filter!, configuration: cfg)
    }

    /// JPEG-encode a CGImage (quality 0.85 by default). Calls: CGImageDestination. Needs: nothing.
    static func encodeJPEG(_ image: CGImage, quality: Double) -> Data? {
        let data = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(data, UTType.jpeg.identifier as CFString, 1, nil) else { return nil }
        CGImageDestinationAddImage(dest, image, [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary)
        guard CGImageDestinationFinalize(dest) else { return nil }
        return data as Data
    }
}
