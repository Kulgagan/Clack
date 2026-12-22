// ScreenReader.swift: the screen as text, fast enough to read again after every click.
//
// The model never gets a picture while it does things: a screenshot costs the 9B 5 to 6 s. Instead each look is
//   1. a capture (about 35 ms), repeated until the screen stops moving (a menu opening, a page loading);
//   2. a comparison with the last look (15 ms), so only the parts that changed are read again with Vision
//      (10 to 45 ms; all of it the first time, about 250 ms);
//   3. the front app's Accessibility elements, open menus, focused field and menu bar, at the same time.
// brain/clack_brain/screen_context.py merges the two and tells the model what is there, or just what changed.
//
// Calls: ScreenCapture.filter / grab (ScreenCaptureKit), ScreenText.recognize (Vision), FrameGrid and ScreenLines
//     (ClackCore), AXSnapshot.capture, AppMenus.paths, AX.
// Needs: Screen Recording for the text and Accessibility for the controls (either part is empty without it).
// Used by: App/TurnController.swift (action.request "controls"), Control/QuickActions.swift (after opening an
//     app), Control/DriveSession.swift (finds a line of text again before clicking it).

import AppKit
@preconcurrency import ApplicationServices
import ClackCore

/// One look at the screen: the message for the brain and the elements its ids stand for.
struct ScreenLook: @unchecked Sendable {
    var result: ActionResult
    var refs: [Int: AXUIElement]
}

/// Reads the screen as text and remembers the last look, so the next one only reads what changed.
actor ScreenReader {
    private struct Seen { var display: UInt32; var grid: FrameGrid; var lines: [ScreenTextItem] }
    private var seen: Seen?
    private var moved: [[Double]] = []  // where the last look differed from the one before

    /// How little may still move for the screen to count as settled (a blinking caret or a spinner is fine).
    private static let still = 0.004

    /// Capture until two looks in a row match, or `settle` seconds are up. Calls: ScreenCapture.grab, grid.
    private func settled(_ display: DisplayGeometry, settle: TimeInterval) async -> (CGImage, FrameGrid)? {
        guard var image = try? await ScreenCapture.grab(display), var grid = Self.grid(image) else { return nil }
        let end = ProcessInfo.processInfo.systemUptime + settle
        while ProcessInfo.processInfo.systemUptime < end {
            try? await Task.sleep(nanoseconds: 50_000_000)
            guard let next = try? await ScreenCapture.grab(display), let g = Self.grid(next) else { break }
            let moved = g.changedFraction(from: grid)
            (image, grid) = (next, g)
            if moved <= Self.still { break }
        }
        return (image, grid)
    }

    /// The text on a display now. Reads only what changed since the last look at it.
    /// Calls: settled, FrameGrid.changedBoxes, ScreenLines, ScreenText.recognize.
    func lines(on display: DisplayGeometry, settle: TimeInterval = 0) async -> [ScreenTextItem] {
        guard let (image, grid) = await settled(display, settle: settle) else { return [] }
        let (W, H) = (display.width, display.height)
        var areas = [[0, 0, W, H]]
        var old: [ScreenTextItem] = []
        moved = []
        if let s = seen, s.display == display.id {
            let boxes = grid.changedBoxes(from: s.grid)
            if boxes.isEmpty { return s.lines }
            // a blinking caret is not news: at least about 12 x 12 points
            moved = boxes.map { [$0.x1 * W, $0.y1 * H, ($0.x2 - $0.x1) * W, ($0.y2 - $0.y1) * H] }.filter { $0[2] * $0[3] > 150 }
            if boxes.reduce(0, { $0 + $1.area }) < 0.45 {
                old = s.lines
                areas = boxes.map {
                    ScreenLines.grow([$0.x1 * W, $0.y1 * H, ($0.x2 - $0.x1) * W, ($0.y2 - $0.y1) * H],
                                     over: s.lines, pad: 6, width: W, height: H)
                }
            }
        }
        var fresh: [ScreenTextItem] = []
        for a in areas {
            // a line in two overlapping areas is kept once
            fresh += Self.read(image, area: a, width: W, height: H).filter { l in
                !fresh.contains { ScreenLines.touches($0.frame, l.frame) && LabelMatch.same($0.text, l.text) }
            }
        }
        let now = ScreenLines.replace(old, in: areas, with: fresh)
        seen = Seen(display: display.id, grid: grid, lines: now)
        return now
    }

    /// Text in one area [x, y, w, h] of the display right now, without touching the remembered look: is the line
    /// Clack is about to click still there? Calls: ScreenCapture.grab, read.
    func lines(on display: DisplayGeometry, in area: [Double]) async -> [ScreenTextItem] {
        guard let image = try? await ScreenCapture.grab(display) else { return [] }
        let a = ScreenLines.grow(area, over: [], pad: 0, width: display.width, height: display.height)
        return Self.read(image, area: a, width: display.width, height: display.height)
    }

    /// Vision on one area, frames in display points. Calls: CGImage.cropping, ScreenText.recognize.
    private static func read(_ image: CGImage, area a: [Double], width: Double, height: Double) -> [ScreenTextItem] {
        let (sx, sy) = (Double(image.width) / width, Double(image.height) / height)
        let px = CGRect(x: a[0] * sx, y: a[1] * sy, width: a[2] * sx, height: a[3] * sy).integral
        guard px.width >= 8, px.height >= 8, let crop = image.cropping(to: px) else { return [] }
        return ScreenText.recognize(crop, displayWidth: Double(crop.width) / sx, displayHeight: Double(crop.height) / sy)
            .map { ScreenTextItem(text: $0.text, frame: [$0.frame[0] + px.minX / sx, $0.frame[1] + px.minY / sy, $0.frame[2], $0.frame[3]]) }
    }

    /// A small grey copy (1/8 size) to compare looks with. Calls: CGContext.
    private static func grid(_ image: CGImage) -> FrameGrid? {
        let (w, h) = (max(1, image.width / 8), max(1, image.height / 8))
        var px = [UInt8](repeating: 0, count: w * h)
        let ok = px.withUnsafeMutableBytes { buf -> Bool in
            guard let c = CGContext(data: buf.baseAddress, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w,
                                    space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return false }
            c.interpolationQuality = .medium
            c.draw(image, in: CGRect(x: 0, y: 0, width: w, height: h))
            return true
        }
        return ok ? FrameGrid(width: w, height: h, pixels: px) : nil
    }

    /// One area of a capture as a small JPEG (longest side 832 px: about 400 tokens for the model, 3 to 4 s to read).
    /// Calls: CGContext, ScreenCapture.encodeJPEG.
    private static func picture(_ image: CGImage, area a: [Double], width: Double, height: Double) -> ScreenImage? {
        let (sx, sy) = (Double(image.width) / width, Double(image.height) / height)
        guard let crop = image.cropping(to: CGRect(x: a[0] * sx, y: a[1] * sy, width: a[2] * sx, height: a[3] * sy).integral) else { return nil }
        let k = min(1, 832 / Double(max(crop.width, crop.height)))
        let (w, h) = (max(1, Int(Double(crop.width) * k)), max(1, Int(Double(crop.height) * k)))
        guard let c = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else { return nil }
        c.interpolationQuality = .high
        c.draw(crop, in: CGRect(x: 0, y: 0, width: w, height: h))
        guard let small = c.makeImage(), let jpeg = ScreenCapture.encodeJPEG(small, quality: 0.8) else { return nil }
        return ScreenImage(jpegB64: jpeg.base64EncodedString(), wPx: w, hPx: h)
    }

    /// Everything about the front app for the brain: its controls and menus (Accessibility) and the text on the
    /// display, once the screen has settled. Calls: lines, AXSnapshot.capture, AppMenus.paths, AX.
    /// Needs: the request (display_id, with_text, with_menus, settle_ms).
    func look(_ r: ActionRequest) async -> ScreenLook {
        let t0 = ProcessInfo.processInfo.systemUptime
        let front = await MainActor.run { NSWorkspace.shared.frontmostApplication }
        let pid = front?.processIdentifier ?? 0
        guard let display = AppWindow.display(pid: pid) ?? Displays.geometry().first(where: { $0.id == r.displayId }) ?? Displays.forTurn() else {
            return ScreenLook(result: .failed(r.requestId, "no display"), refs: [:])
        }
        let settle = Double(r.settleMs ?? 0) / 1000
        // Text first: it is what waits for the screen to settle, and the controls must be read after that.
        let text = r.withText ?? false ? await lines(on: display, settle: settle) : []
        let menus = r.withMenus ?? false
        let (els, refs, below, win, menuPaths, focus): ([AXElementInfo], [Int: AXUIElement], [String], AppWindow, [String], FocusInfo?) =
            await Task.detached(priority: .userInitiated) {
                let (els, refs) = AXSnapshot.capture(pid: pid, display: display, budget: 0.35, maxElements: 600)
                return (els, refs, AXSnapshot.lastBelow, AppWindow.focused(pid: pid, display: display), menus ? AppMenus.paths(pid: pid) : [],
                        FocusInfo.now(display: display))
            }.value
        var out = ActionResult(requestId: r.requestId, app: FrontApp(front), windowTitle: win.title, elements: els, screenText: text)
        out.displayId = display.id
        out.moved = moved
        out.below = below
        out.windowFrame = win.frame
        out.menus = menuPaths
        out.focused = focus
        if r.withImage ?? false, let shot = try? await ScreenCapture.grab(display) {
            // In a browser, the page alone: more detail for what matters, and nothing of the toolbar to click by mistake.
            let page = els.filter { $0.role == "AXWebArea" && $0.frame[2] > 200 && $0.frame[3] > 150 }.max { $0.frame[2] * $0.frame[3] < $1.frame[2] * $1.frame[3] }
            let f = (page?.frame ?? win.frame).map { ScreenLines.grow($0, over: [], pad: 0, width: display.width, height: display.height) } ?? [0, 0, display.width, display.height]
            out.image = Self.picture(shot, area: f, width: display.width, height: display.height)
            out.imageFrame = f
        }
        out.readMs = Int((ProcessInfo.processInfo.systemUptime - t0) * 1000)
        return ScreenLook(result: out, refs: refs)
    }
}

/// The focused window's title and frame in display points. Calls: AX. Needs: Accessibility.
struct AppWindow: Sendable {
    var title = ""
    var frame: [Double]?
    /// The display the front window is on (an app can open on another one than the pointer is on), nil without
    /// a window. Calls: AX, Displays.map. Needs: the app's pid.
    static func display(pid: pid_t) -> DisplayGeometry? {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.25)
        guard let w = AX.element(app, kAXFocusedWindowAttribute as String), let f = AX.frame(w) else { return nil }
        return Displays.map().display(atGlobalX: f.midX, y: f.midY)
    }

    /// Calls: AX.element / string / frame. Needs: the app's pid.
    static func focused(pid: pid_t, display: DisplayGeometry) -> AppWindow {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.25)
        guard let w = AX.element(app, kAXFocusedWindowAttribute as String) else { return AppWindow() }
        let f = AX.frame(w).map { display.local($0) }
        return AppWindow(title: AX.string(w, kAXTitleAttribute as String), frame: f)
    }
}

extension FocusInfo {
    /// The field that would receive typing now. Calls: AX.focusedElement / string / frame. Needs: Accessibility.
    static func now(display: DisplayGeometry) -> FocusInfo? {
        guard let el = AX.focusedElement() else { return nil }
        let role = AX.string(el, kAXRoleAttribute as String)
        let secure = AX.string(el, kAXSubroleAttribute as String) == (kAXSecureTextFieldSubrole as String)
        let f = AX.frame(el).map { display.local($0) }
        return FocusInfo(role: role, secure: secure, frame: f, value: secure ? "" : String(AX.string(el, kAXValueAttribute as String).suffix(200)))
    }
}

private extension DisplayGeometry {
    /// A global frame as [x, y, w, h] on this display. Calls: nothing.
    func local(_ r: CGRect) -> [Double] { [Double(r.minX) - x, Double(r.minY) - y, Double(r.width), Double(r.height)] }
}
