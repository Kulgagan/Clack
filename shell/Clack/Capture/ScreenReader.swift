// ScreenReader.swift: the screen as text, fast enough to read again after every click.
//
// The model never gets a picture while it does things: a screenshot costs the 9B 5 to 6 s. Instead each look is
//   1. after an action, a wait for its effect: the screen just before it was kept (before), and is compared with captures
//      and with what Accessibility says until something has reacted and come to rest (Core/Reaction.swift);
//   2. a comparison with the last look (15 ms), so only the parts that changed are read again with Vision
//      (10 to 45 ms; all of it the first time, about 250 ms);
//   3. the front app's Accessibility elements, open menus, focused field and menu bar.
// brain/clack_brain/screen_context.py merges the two and tells the model what is there, or just what changed.
//
// Calls: ScreenCapture.filter / grab (ScreenCaptureKit), ScreenText.recognize (Vision), FrameGrid, ScreenLines, ReactionJudge
//     and RestlessTiles (ClackCore), AXSnapshot.capture, AXWatcher, AppMenus.paths, AX.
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
    private var lastTree = AXTree()     // the elements of the last look
    private var lastFacts: Facts?       // window, focus and page at the last look: what the brain goes by
    private var before: Before?
    private let watcher = AXWatcher()

    // MARK: - before an action

    /// What Accessibility says in a few quick questions (1 to 3 ms when the app is not busy). Calls: nothing.
    struct Facts: Equatable, Sendable {
        var pid: pid_t = 0
        var title = ""
        var focus: [Double] = []     // the focused element's frame, global
        var focusValue = ""
        var pageAddress = ""
        var loading = false
        var busy = false             // the app did not answer: it is doing something
    }

    /// The screen just before an action, to tell its effect from everything else. Calls: nothing.
    private struct Before {
        var id: String
        var display: DisplayGeometry
        var grid: FrameGrid?
        var spot: FrameGrid?         // the target, in more detail
        var spotArea: [Double]?      // where that is, in display points
        var restless = RestlessTiles()
        var facts: Facts
        var target: AXUIElement?
        var role = "", label = "", value = ""
        var menuOpen = false
    }

    /// Get ready for an action: keep a picture of the screen and start listening to the app. Called as the buddy sets off,
    /// so it costs no time. Calls: AXWatcher.watch, ScreenCapture.grab, facts.
    func begin(_ id: String, display: DisplayGeometry) async {
        let pid = await MainActor.run { NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0 }
        let w = watcher
        await MainActor.run { w.watch(pid) }
        let shot = try? await ScreenCapture.grab(display)
        before = Before(id: id, display: display, grid: shot.flatMap { Self.grid($0) }, facts: Self.facts(pid: pid, page: lastTree.page))
    }

    /// The action happens next, on this target (nil: keys, a menu). A second picture shows what moves by itself.
    /// Calls: ScreenCapture.grab, RestlessTiles.before, AXWatcher.arm.
    func ready(target: AXUIElement?, at frame: CGRect?, again: Bool) async {
        guard var b = before else { return }
        if again, let shot = try? await ScreenCapture.grab(b.display), let g = Self.grid(shot) {
            if let old = b.grid { b.restless.before(g.changed(from: old)) }
            b.grid = g
            if let f = frame, f.width > 0 {
                let a = ScreenLines.grow([Double(f.minX) - b.display.x, Double(f.minY) - b.display.y, Double(f.width), Double(f.height)], over: [], pad: 6,
                                         width: b.display.width, height: b.display.height)
                b.spotArea = a
                b.spot = Self.grid(shot, area: a, of: b.display)
            }
            b.facts = Self.facts(pid: b.facts.pid, page: lastTree.page)
        }
        if let target {
            AXUIElementSetMessagingTimeout(target, 0.25)
            b.target = target
            b.role = AX.string(target, kAXRoleAttribute as String)
            b.label = DriveSession.name(target)
            b.value = AX.string(target, kAXValueAttribute as String)
        }
        b.menuOpen = Self.menuOpen(pid: b.facts.pid)
        before = b
        watcher.arm(target: b.target)
    }

    /// Is the window, the keyboard or the target another than at the brain's last look? Digits do not count ("(3) Inbox").
    /// Calls: nothing. Needs: ready.
    func stale(typing: Bool, was: String?) -> Bool {
        guard let b = before, let then = lastFacts, !b.facts.busy, !then.busy else { return false }
        func bare(_ s: String) -> String { s.filter { !$0.isNumber } }
        if b.facts.pid != then.pid || bare(b.facts.title) != bare(then.title) { return true }
        if typing, b.facts.focus != then.focus { return true }
        if let was, let now = ["0": "off", "1": "on"][b.value], now != was { return true }
        return false
    }

    /// Calls: AX. Needs: the app in front; `page`, the web page of the last look (found again when it was replaced).
    private static func facts(pid: pid_t, page: AXUIElement?) -> Facts {
        var f = Facts(pid: pid)
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.15)
        let (w, e) = AX.ask(app, kAXFocusedWindowAttribute as String)
        if e == .cannotComplete { f.busy = true; return f }
        if let w, CFGetTypeID(w) == AXUIElementGetTypeID() { f.title = AX.string(w as! AXUIElement, kAXTitleAttribute as String) }
        if let el = AX.element(app, kAXFocusedUIElementAttribute as String) {
            if let r = AX.frame(el) { f.focus = [Double(r.minX), Double(r.minY), Double(r.width), Double(r.height)] }
            if AX.string(el, kAXSubroleAttribute as String) != (kAXSecureTextFieldSubrole as String) {
                f.focusValue = String(AX.string(el, kAXValueAttribute as String).suffix(2000))
            }
        }
        if let page {
            let (url, gone) = AX.ask(page, kAXURLAttribute as String)
            if gone == .invalidUIElement { f.loading = true }  // the page was replaced by another one
            f.pageAddress = (url as? URL)?.absoluteString ?? ""
            if let done = AX.bool(page, "AXLoaded"), !done { f.loading = true }
            if let part = AX.attr(page, "AXLoadingProgress") as? NSNumber, part.doubleValue > 0, part.doubleValue < 1 { f.loading = true }
        }
        return f
    }

    /// Is a menu of this app open? Calls: AX.
    private static func menuOpen(pid: pid_t) -> Bool {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.15)
        if let f = AX.element(app, kAXFocusedUIElementAttribute as String) {
            let role = AX.string(f, kAXRoleAttribute as String)
            if role == (kAXMenuRole as String) || role == (kAXMenuItemRole as String) { return true }
        }
        return AX.children(app).contains { AX.string($0, kAXRoleAttribute as String) == (kAXMenuRole as String) }
    }

    // MARK: - waiting for the effect

    /// Sample the screen until the judge can say how the action went. `there`: what an opened app or page has to look like
    /// (open). Calls: facts, met, ScreenCapture.grab, ReactionJudge.add, RestlessTiles.seen. Needs: begin and ready.
    private func wait(_ r: ActionRequest, limits: ReactionLimits, there: (@Sendable (Facts) -> Bool?)? = nil) async -> (ReactionOutcome, [String]) {
        guard var b = before else { return (.changed, []) }
        let start = ProcessInfo.processInfo.systemUptime
        var judge = ReactionJudge(limits), last = b.grid, signs: [String] = [], page = lastTree.page
        while true {
            let pid = await MainActor.run { NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0 }
            var f = Self.facts(pid: pid, page: page)
            if f.loading, let p = page, AX.ask(p, kAXRoleAttribute as String).1 == .invalidUIElement {
                page = Self.findPage(pid: pid)  // the browser made a new one for the new address
                f = Self.facts(pid: pid, page: page)
            }
            let met = there?(f) ?? Self.met(r, b, f)
            // a menu that is open keeps its app from answering: that is not loading
            var s = ReactionSample(t: 0, loading: f.loading || (f.busy && r.expect != "menu"), met: met)
            if met != true || limits.rest {  // confirmed already: no picture needed
                if let shot = try? await ScreenCapture.grab(b.display), let g = Self.grid(shot) {
                    let t = (ProcessInfo.processInfo.systemUptime - start) * 1000
                    if let l = last { s.moving = b.restless.seen(g.changed(from: l), at: t).count }
                    if let old = b.grid {
                        var diff = g.changed(from: old).subtracting(b.restless.known)
                        if let a = b.spotArea {
                            let (W, H) = (b.display.width, b.display.height)
                            diff.subtract(g.tiles(under: .init(x1: a[0] / W, y1: a[1] / H, x2: (a[0] + a[2]) / W, y2: (a[1] + a[3]) / H)))
                            if let was = b.spot, let now = Self.grid(shot, area: a, of: b.display) { s.near = now.changedFraction(from: was) > 0.01 }
                        }
                        s.tiles = diff.count
                    }
                    last = g
                }
            }
            var focusMoved = !f.busy && f.focus != b.facts.focus
            if focusMoved, let a = b.spotArea, f.focus.count == 4 {  // to the clicked thing itself: it felt the click, no more
                let (x, y) = (f.focus[0] + f.focus[2] / 2 - b.display.x, f.focus[1] + f.focus[3] / 2 - b.display.y)
                if x >= a[0], x <= a[0] + a[2], y >= a[1], y <= a[1] + a[3] { (focusMoved, s.near) = (false, true) }
            }
            if watcher.targetSpoke { s.near = true }
            for (sign, differs) in [("app", pid != b.facts.pid), ("title", !f.busy && f.title != b.facts.title), ("focus", focusMoved)]
            where differs && !signs.contains(sign) { signs.append(sign) }
            for sign in watcher.signs where !signs.contains(sign) { signs.append(sign) }
            s.signs = signs
            s.t = (ProcessInfo.processInfo.systemUptime - start) * 1000
            if let how = judge.add(s) {
                before = b
                return (how, signs + (s.tiles > 0 ? ["picture"] : []) + (s.near ? ["target"] : []))
            }
            try? await Task.sleep(nanoseconds: 40_000_000)
            if Task.isCancelled { return (.changed, signs) }
        }
    }

    /// Is the effect the brain expects there? nil when it named none, or when there is no telling. Calls: AX.
    private static func met(_ r: ActionRequest, _ b: Before, _ f: Facts) -> Bool? {
        switch r.expect ?? "" {
        case "toggled": return value(of: b).map { $0 != b.value }
        case "chosen": return value(of: b).map { ["1", "true", "selected"].contains($0) }
        case "focused":
            guard let t = b.target, let box = AX.frame(t), f.focus.count == 4 else { return nil }
            return box.insetBy(dx: -4, dy: -4).contains(CGPoint(x: f.focus[0] + f.focus[2] / 2, y: f.focus[1] + f.focus[3] / 2))
        case "text":
            func bare(_ s: String) -> String { s.filter { !$0.isWhitespace }.lowercased() }
            return f.focus.isEmpty ? nil : bare(f.focusValue).contains(bare(String((r.expectText ?? "").suffix(1000))))
        case "menu": return !b.menuOpen && menuOpen(pid: f.pid)
        case "page": return f.busy ? false : (f.title != b.facts.title || (f.pageAddress != b.facts.pageAddress && !f.pageAddress.isEmpty))
        default: return nil
        }
    }

    /// The target's value now. Apps built with SwiftUI replace a control when it changes: then it is what is in its place
    /// with the same role and name. nil when it is gone. Calls: AX, AXUIElementCopyElementAtPosition.
    private static func value(of b: Before) -> String? {
        guard let t = b.target else { return nil }
        let (v, e) = AX.ask(t, kAXValueAttribute as String)
        if e == .success { return (v as? NSNumber)?.stringValue ?? (v as? String) ?? "" }
        guard e == .invalidUIElement, let a = b.spotArea else { return nil }
        var el: AXUIElement?
        let (x, y) = (b.display.x + a[0] + a[2] / 2, b.display.y + a[1] + a[3] / 2)
        guard AXUIElementCopyElementAtPosition(AXUIElementCreateApplication(b.facts.pid), Float(x), Float(y), &el) == .success, let el,
              AX.string(el, kAXRoleAttribute as String) == b.role, LabelMatch.same(DriveSession.name(el), b.label) || b.label.isEmpty else { return nil }
        return AX.string(el, kAXValueAttribute as String)
    }

    /// The web page in the front window: down from the window, at most 60 ms. Calls: AX.
    private static func findPage(pid: pid_t) -> AXUIElement? {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.15)
        guard let w = AX.element(app, kAXFocusedWindowAttribute as String) else { return nil }
        let end = ProcessInfo.processInfo.systemUptime + 0.06
        var queue = [w]
        while !queue.isEmpty, ProcessInfo.processInfo.systemUptime < end {
            let el = queue.removeFirst()
            if AX.string(el, kAXRoleAttribute as String) == "AXWebArea" { return el }
            queue += AX.children(el)
        }
        return nil
    }

    // MARK: - reading

    /// The text on a display now. Reads only what changed since the last look at it.
    /// Calls: ScreenCapture.grab, FrameGrid.changedBoxes, ScreenLines, ScreenText.recognize.
    func lines(on display: DisplayGeometry) async -> [ScreenTextItem] {
        guard let image = try? await ScreenCapture.grab(display), let grid = Self.grid(image) else { return [] }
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

    /// One area of a capture at half size, to see small changes in the target itself. Calls: grid.
    private static func grid(_ image: CGImage, area a: [Double], of d: DisplayGeometry) -> FrameGrid? {
        let (sx, sy) = (Double(image.width) / d.width, Double(image.height) / d.height)
        let px = CGRect(x: a[0] * sx, y: a[1] * sy, width: a[2] * sx, height: a[3] * sy).integral
        guard px.width >= 4, px.height >= 4, let crop = image.cropping(to: px) else { return nil }
        return grid(crop, by: 2)
    }

    /// A small grey copy (1/8 size) to compare looks with. Calls: CGContext.
    private static func grid(_ image: CGImage, by k: Int = 8) -> FrameGrid? {
        let (w, h) = (max(1, image.width / k), max(1, image.height / k))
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

    /// A look for the act loop: after an action, once its effect shows; else as it is now.
    /// Calls: wait, read. Needs: the request (after, expect, display_id, with_text, with_menus).
    func look(_ r: ActionRequest) async -> ScreenLook {
        let t0 = ProcessInfo.processInfo.systemUptime
        guard let id = r.after, !id.isEmpty, let b = before, b.id == id else {
            if let ms = r.settleMs, ms > 0 { try? await Task.sleep(nanoseconds: UInt64(min(ms, 5000)) * 1_000_000) }
            return await read(r, nil, [], since: t0)
        }
        var limits = ReactionLimits()
        limits.rest = r.expect == "page"
        let (how, signs) = await wait(r, limits: limits)
        return await read(r, how, signs, since: t0)
    }

    /// A look after opening an app or a page: once `there` says it is what the front window shows.
    /// Calls: wait, read. Needs: begin and ready before it was opened.
    func opened(_ r: ActionRequest, newWindow: Bool, there: @escaping @Sendable (Facts) -> Bool?) async -> ScreenLook {
        let t0 = ProcessInfo.processInfo.systemUptime
        var limits = ReactionLimits()
        (limits.react, limits.grace, limits.rest) = (5000, 2500, newWindow)
        let (how, signs) = await wait(r, limits: limits, there: there)
        return await read(r, how, signs, since: t0)
    }

    /// A browser that has not said yet what is on its page: no page at all, or nothing in it. Calls: nothing.
    private static func pageIsMissing(_ t: AXTree) -> Bool {
        guard let p = t.elements.first(where: { $0.role == "AXWebArea" })?.frame else { return true }
        return !t.elements.contains { e in
            let (x, y) = (e.frame[0] + e.frame[2] / 2, e.frame[1] + e.frame[3] / 2)
            return e.role != "AXWebArea" && x >= p[0] && x <= p[0] + p[2] && y >= p[1] && y <= p[1] + p[3]
        }
    }

    /// Everything about the front app for the brain: its controls and menus (Accessibility) and the text on the display.
    /// If the picture changed and the elements are still the old ones, they are read again until they follow: some apps
    /// update them a moment later. Calls: lines, AXSnapshot.capture, AppMenus.paths, AX.
    private func read(_ r: ActionRequest, _ how: ReactionOutcome?, _ signs: [String], since t0: TimeInterval) async -> ScreenLook {
        let front = await MainActor.run { NSWorkspace.shared.frontmostApplication }
        let pid = front?.processIdentifier ?? 0
        guard let display = AppWindow.display(pid: pid) ?? Displays.geometry().first(where: { $0.id == r.displayId }) ?? Displays.forTurn() else {
            return ScreenLook(result: .failed(r.requestId, "no display"), refs: [:])
        }
        let waited = Int((ProcessInfo.processInfo.systemUptime - t0) * 1000)
        let text = r.withText ?? false ? await lines(on: display) : []
        let menus = r.withMenus ?? false
        let old = lastTree.elements, behind = how == .changed && signs.contains("picture")
        let (tree, win, menuPaths, focus): (AXTree, AppWindow, [String], FocusInfo?) =
            await Task.detached(priority: .userInitiated) {
                var tree = AXSnapshot.capture(pid: pid, display: display, budget: 0.7, maxElements: 1500)
                let end = ProcessInfo.processInfo.systemUptime + 0.7
                while (behind && !old.isEmpty && tree.elements == old && tree.cut.isEmpty && ProcessInfo.processInfo.systemUptime < end)
                    || (WebAccessibility.isBuilding(pid: pid) && Self.pageIsMissing(tree)) {
                    try? await Task.sleep(nanoseconds: 100_000_000)
                    tree = AXSnapshot.capture(pid: pid, display: display, budget: 0.7, maxElements: 1500)
                }
                if !Self.pageIsMissing(tree) { WebAccessibility.built(pid: pid) }
                return (tree, AppWindow.focused(pid: pid, display: display), menus ? AppMenus.paths(pid: pid) : [], FocusInfo.now(display: display))
            }.value
        lastTree = tree
        lastFacts = Self.facts(pid: pid, page: tree.page)
        var out = ActionResult(requestId: r.requestId, app: FrontApp(front), windowTitle: win.title, elements: tree.elements, screenText: text)
        out.displayId = display.id
        out.moved = moved
        out.below = tree.below
        out.areas = tree.areas
        out.windowFrame = win.frame
        out.menus = menuPaths
        out.focused = focus
        out.cut = tree.cut.isEmpty ? nil : tree.cut
        if let how { (out.outcome, out.waitedMs, out.signs) = (how, waited, signs) }
        if r.withImage ?? false, let shot = try? await ScreenCapture.grab(display) {
            // In a browser, the page alone: more detail for what matters, and nothing of the toolbar to click by mistake.
            let page = tree.elements.filter { $0.role == "AXWebArea" && $0.frame[2] > 200 && $0.frame[3] > 150 }.max { $0.frame[2] * $0.frame[3] < $1.frame[2] * $1.frame[3] }
            let f = (page?.frame ?? win.frame).map { ScreenLines.grow($0, over: [], pad: 0, width: display.width, height: display.height) } ?? [0, 0, display.width, display.height]
            out.image = Self.picture(shot, area: f, width: display.width, height: display.height)
            out.imageFrame = f
        }
        out.readMs = Int((ProcessInfo.processInfo.systemUptime - t0) * 1000)
        return ScreenLook(result: out, refs: tree.refs)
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
