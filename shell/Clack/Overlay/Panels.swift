// Panels.swift: the small interactive windows Clack shows over other apps.
//
// Cards, the 3D model panel, the typed-question box, the transcript/notice bubble, agent
// permission prompts and agent job cards. All are non-activating (they never steal focus
// except the text box while typing) and hidden from screen capture.
//
// Calls: AppKit (NSPanel, NSTextField, NSVisualEffectView), WebKit (3D panel loads
//     clack://local/scene3d.html via WebAssets; Three.js runs in Resources/web/scene3d.html).
// Needs: brain messages (card.show, scene.show / focus, permission.request, job.update) routed
//     through Overlay/OverlayManager.swift and App/TurnController.swift.
// Used by: Overlay/OverlayManager.swift (CardPanel, Scene3DPanel, JobPanel, BubblePanel),
//     App/TurnController.swift (TextBoxPanel, PromptPanel, bubble notices).

import AppKit
import ClackCore
import WebKit

/// Base for interactive panels that never steal focus from the user's app.
class NonActivatingPanel: NSPanel {
    /// Floating, all-Spaces, transparent-titlebar panel. Calls: NSPanel. Needs: a size; resizable / closable flags.
    init(rect: NSRect, resizable: Bool = false, closable: Bool = true) {
        var style: NSWindow.StyleMask = [.nonactivatingPanel, .titled, .fullSizeContentView]
        if resizable { style.insert(.resizable) }
        if closable { style.insert(.closable) }
        super.init(contentRect: rect, styleMask: style, backing: .buffered, defer: false)
        isFloatingPanel = true
        level = .floating
        hidesOnDeactivate = false
        titleVisibility = .hidden
        titlebarAppearsTransparent = true
        isMovableByWindowBackground = true
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        sharingType = .none
        isReleasedWhenClosed = false
    }
}

// MARK: - Cards (BUILD.md 13.5)

/// Card (card.show): title + body with **bold** and `code`, auto-dismiss unless hovered.
/// Calls: NSVisualEffectView, NSTrackingArea. Needs: card text from the brain.
final class CardPanel: NonActivatingPanel {
    let cardId: String
    var onClose: ((String) -> Void)?
    private var dismissWork: DispatchWorkItem?
    private var hovering = false
    private let titleLabel = NSTextField(labelWithString: "")
    private let bodyLabel = NSTextField(wrappingLabelWithString: "")
    private var tracking: NSTrackingArea?

    /// Build the card UI. Calls: lightMarkdown, layoutContent. Needs: id, title, body.
    init(cardId: String, title: String, body: String) {
        self.cardId = cardId
        super.init(rect: NSRect(x: 0, y: 0, width: 300, height: 120))
        let bg = NSVisualEffectView()
        bg.material = .hudWindow
        bg.state = .active
        bg.wantsLayer = true
        bg.layer?.cornerRadius = 12
        contentView = bg
        titleLabel.font = NSFont.systemFont(ofSize: 14, weight: .semibold)
        titleLabel.stringValue = title
        bodyLabel.font = NSFont.systemFont(ofSize: 13)
        bodyLabel.attributedStringValue = Self.lightMarkdown(body)
        bodyLabel.maximumNumberOfLines = 0
        bg.addSubview(titleLabel)
        bg.addSubview(bodyLabel)
        layoutContent(width: 300)
    }

    /// Render **bold** and `inline code` only. Calls: NSAttributedString. Needs: nothing.
    static func lightMarkdown(_ s: String) -> NSAttributedString {
        // bold (**x**) and inline code (`x`) only
        let out = NSMutableAttributedString()
        let base: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: 13), .foregroundColor: NSColor.labelColor]
        var i = s.startIndex
        while i < s.endIndex {
            if s[i...].hasPrefix("**"), let end = s[s.index(i, offsetBy: 2)...].range(of: "**") {
                let inner = String(s[s.index(i, offsetBy: 2)..<end.lowerBound])
                out.append(NSAttributedString(string: inner, attributes: base.merging([.font: NSFont.systemFont(ofSize: 13, weight: .bold)]) { $1 }))
                i = end.upperBound
            } else if s[i] == "`", let end = s[s.index(after: i)...].firstIndex(of: "`") {
                let inner = String(s[s.index(after: i)..<end])
                out.append(NSAttributedString(string: inner, attributes: base.merging([.font: NSFont.monospacedSystemFont(ofSize: 12, weight: .regular),
                                                                                       .backgroundColor: NSColor.quaternaryLabelColor]) { $1 }))
                i = s.index(after: end)
            } else {
                out.append(NSAttributedString(string: String(s[i]), attributes: base))
                i = s.index(after: i)
            }
        }
        return out
    }

    /// Size the card to its text and refresh the hover tracking area. Calls: NSTextField.sizeThatFits. Needs: nothing.
    private func layoutContent(width: CGFloat) {
        let pad: CGFloat = 14
        let bodySize = bodyLabel.sizeThatFits(NSSize(width: width - 2 * pad, height: 400))
        let h = pad + 30 + bodySize.height + pad
        setContentSize(NSSize(width: width, height: h))
        titleLabel.frame = NSRect(x: pad, y: h - pad - 22, width: width - 2 * pad - 20, height: 20)
        bodyLabel.frame = NSRect(x: pad, y: pad, width: width - 2 * pad, height: bodySize.height)
        if let t = tracking { contentView?.removeTrackingArea(t) }
        let ta = NSTrackingArea(rect: NSRect(x: 0, y: 0, width: width, height: h), options: [.mouseEnteredAndExited, .activeAlways], owner: self, userInfo: nil)
        contentView?.addTrackingArea(ta)
        tracking = ta
    }

    /// Hovering keeps the card open. Calls: nothing. Needs: nothing.
    override func mouseEntered(with event: NSEvent) { hovering = true; dismissWork?.cancel() }
    /// Leaving restarts a 6 s dismiss. Calls: scheduleDismiss. Needs: nothing.
    override func mouseExited(with event: NSEvent) { hovering = false; scheduleDismiss(after: 6) }

    /// Place beside the anchor (last POINT) or at the display's top-right. Calls: CGDisplayBounds, setFrameOrigin. Needs: the anchor and display.
    func place(nearGlobal anchor: CGPoint?, display: DisplayGeometry?) {
        let primaryH = CGDisplayBounds(CGMainDisplayID()).height
        let size = frame.size
        var gx: CGFloat, gy: CGFloat
        if let a = anchor, let d = display {
            gx = a.x + 40
            if gx + size.width > d.x + d.width - 10 { gx = a.x - size.width - 40 }
            gy = max(d.y + 30, min(a.y - size.height / 2, d.y + d.height - size.height - 20))
        } else if let d = display {
            gx = d.x + d.width - size.width - 24
            gy = d.y + 60
        } else {
            gx = 100; gy = 100
        }
        setFrameOrigin(NSPoint(x: gx, y: primaryH - gy - size.height))
        orderFrontRegardless()
    }

    /// Close after a delay unless hovered. Calls: closeCard. Needs: nothing.
    func scheduleDismiss(after seconds: TimeInterval) {
        dismissWork?.cancel()
        guard !hovering else { return }
        let w = DispatchWorkItem { [weak self] in self?.closeCard() }
        dismissWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: w)
    }

    /// Hide and report ui.card_closed. Calls: onClose. Needs: nothing.
    func closeCard() {
        orderOut(nil)
        onClose?(cardId)
    }

    /// The close button closes the card. Calls: closeCard. Needs: nothing.
    override func performClose(_ sender: Any?) { closeCard() }
}

// MARK: - 3D scene panel (BUILD.md 14.5)

/// 3D model panel (scene.show): a resizable WKWebView running scene3d.html (Three.js, orbit controls).
/// Calls: WebAssets, WKUserContentController ("clack" message handler). Needs: scene JSON from the brain.
final class Scene3DPanel: NonActivatingPanel, WKScriptMessageHandler {
    let web: WKWebView
    private(set) var sceneId: String?
    private var ready = false
    private var pending: [String] = []
    var onPartClicked: ((String, String) -> Void)?
    var onClosed: ((String) -> Void)?

    /// Create the web view and load scene3d.html. Calls: WebAssets.configuration / url, WeakHandler. Needs: nothing.
    init() {
        let cfg = WebAssets.configuration()
        let ucc = WKUserContentController()
        cfg.userContentController = ucc
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 640, height: 480), configuration: cfg)
        super.init(rect: NSRect(x: 0, y: 0, width: 640, height: 480), resizable: true)
        ucc.add(WeakHandler(self), name: "clack")
        level = .floating
        title = "Clack 3D"
        contentView = web
        minSize = NSSize(width: 360, height: 280)
        web.load(URLRequest(url: WebAssets.url("scene3d.html")))
    }

    /// Load a scene (window.scene3d.load) and show the panel top-right. Calls: call. Needs: scene JSON (scene3d/validate.py output).
    func show(sceneId: String, sceneJSON: String) {
        self.sceneId = sceneId
        call("window.scene3d.load(\(sceneJSON), \(Self.quote(sceneId)))")
        if !isVisible {
            if let s = NSScreen.main {
                let f = s.visibleFrame
                setFrameOrigin(NSPoint(x: f.maxX - frame.width - 30, y: f.maxY - frame.height - 30))
            }
            orderFrontRegardless()
        }
    }

    /// Highlight a part and move the camera (window.scene3d.focus). Calls: call. Needs: a part id.
    func focus(partId: String) { call("window.scene3d.focus(\(Self.quote(partId)))") }

    /// Quote a string as a JavaScript literal. Calls: JSONSerialization. Needs: nothing.
    static func quote(_ s: String) -> String {
        let d = try? JSONSerialization.data(withJSONObject: [s])
        let a = d.flatMap { String(data: $0, encoding: .utf8) } ?? "[\"\"]"
        return String(a.dropFirst().dropLast())
    }

    /// Run JavaScript now, or after the page reports ready. Calls: WKWebView.evaluateJavaScript. Needs: nothing.
    private func call(_ js: String) {
        if ready { web.evaluateJavaScript(js, completionHandler: nil) } else { pending.append(js) }
    }

    /// Messages from scene3d.html: ready, part_clicked (asks the brain about the part), close. Calls: onPartClicked, close. Needs: nothing.
    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
        switch type {
        case "ready":
            ready = true
            pending.forEach { web.evaluateJavaScript($0, completionHandler: nil) }
            pending.removeAll()
        case "part_clicked":
            if let pid = body["partId"] as? String, let sid = sceneId { onPartClicked?(sid, pid) }
        case "close":
            close()
        default: break
        }
    }

    /// Close and report ui.scene_closed. Calls: onClosed. Needs: nothing.
    override func close() {
        super.close()
        if let sid = sceneId { onClosed?(sid) }
    }
}

/// Avoid a retain cycle between WKUserContentController and its handler.
final class WeakHandler: NSObject, WKScriptMessageHandler {
    weak var target: WKScriptMessageHandler?
    /// Calls: nothing. Needs: the real handler.
    init(_ t: WKScriptMessageHandler) { target = t }
    /// Forward to the target if it still exists. Calls: target.userContentController. Needs: nothing.
    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage) {
        target?.userContentController(uc, didReceive: message)
    }
}

// MARK: - Typed question box (BUILD.md 13.1, double-tap Control)

/// Typed question box (double-tap Control): Enter submits, Esc cancels.
/// Calls: NSTextField delegate. Needs: nothing.
final class TextBoxPanel: NonActivatingPanel, NSTextFieldDelegate {
    let field = NSTextField()
    var onSubmit: ((String) -> Void)?
    var onCancel: (() -> Void)?

    /// Build the box. Calls: NSVisualEffectView, NSTextField. Needs: nothing.
    init() {
        super.init(rect: NSRect(x: 0, y: 0, width: 520, height: 56), closable: false)
        let bg = NSVisualEffectView()
        bg.material = .hudWindow
        bg.state = .active
        bg.wantsLayer = true
        bg.layer?.cornerRadius = 14
        contentView = bg
        field.placeholderString = "Ask Clack about your screen..."
        field.font = NSFont.systemFont(ofSize: 17)
        field.isBordered = false
        field.drawsBackground = false
        field.focusRingType = .none
        field.delegate = self
        field.frame = NSRect(x: 16, y: 14, width: 488, height: 28)
        bg.addSubview(field)
    }

    /// Takes focus while typing. Calls: nothing. Needs: nothing.
    override var canBecomeKey: Bool { true }

    /// Show centered near the top third of the display and focus the field. Calls: makeKeyAndOrderFront. Needs: the turn's display.
    func present(onDisplay d: DisplayGeometry?) {
        field.stringValue = ""
        let primaryH = CGDisplayBounds(CGMainDisplayID()).height
        if let d {
            let gx = d.x + (d.width - frame.width) / 2, gy = d.y + d.height * 0.28
            setFrameOrigin(NSPoint(x: gx, y: primaryH - gy - frame.height))
        }
        makeKeyAndOrderFront(nil)
        makeFirstResponder(field)
    }

    /// Enter -> onSubmit (or onCancel if empty); Esc -> onCancel. Calls: onSubmit, onCancel. Needs: nothing.
    func control(_ control: NSControl, textView: NSTextView, doCommandBy sel: Selector) -> Bool {
        if sel == #selector(NSResponder.insertNewline(_:)) {
            let t = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            orderOut(nil)
            if t.isEmpty { onCancel?() } else { onSubmit?(t) }
            return true
        }
        if sel == #selector(NSResponder.cancelOperation(_:)) {
            orderOut(nil)
            onCancel?()
            return true
        }
        return false
    }
}

// MARK: - Bubble (live transcript, short notices)

/// The bubble by the caret (dictation's live words, "Listening...", "Transcribing...", short notices):
/// Liquid Glass whose clear edge bends and mirrors what is behind it, melting into a frosted middle so
/// the words read over anything. A capsule for one line, a rounded card when the words wrap (up to three
/// lines, keeping the newest); it glides to its new size as the words come in.
/// Click-through, never takes focus, hidden from screen capture.
/// Calls: LiquidGlassView (Overlay/LiquidGlass.swift), NSAnimationContext. Needs: nothing.
final class BubblePanel: NSPanel {
    private let glass = LiquidGlassView(style: .lens, cornerRadius: 20)
    private let label = NSTextField(wrappingLabelWithString: "")
    private var hideWork: DispatchWorkItem?
    static let font = NSFont.systemFont(ofSize: 14, weight: .medium)
    static let padX: CGFloat = 16, padY: CGFloat = 10, maxWidth: CGFloat = 380
    static let frost: CGFloat = 0.85  // the middle frosted enough to read over busy text; the rim stays a clear lens

    /// Build the click-through glass bubble. Calls: NSPanel, LiquidGlassView. Needs: nothing.
    init() {
        super.init(contentRect: NSRect(x: 0, y: 0, width: 300, height: 40), styleMask: [.borderless, .nonactivatingPanel],
                   backing: .buffered, defer: false)
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false  // the glass draws its own edge and depth
        level = .screenSaver
        ignoresMouseEvents = true
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        sharingType = .none
        glass.rim = 1
        glass.feather = 9  // a thin clear edge that fades into full frost 10 pt in
        glass.frostStrength = Self.frost
        contentView = glass
        label.font = Self.font
        label.textColor = .labelColor  // follows the glass: light over dark content, dark over light
        label.maximumNumberOfLines = 0
        label.lineBreakMode = .byWordWrapping  // wraps; newest() keeps it to three lines
        glass.contentView.addSubview(label)
    }

    /// Never takes focus. Calls: nothing. Needs: nothing.
    override var canBecomeKey: Bool { false }

    /// Show near a global point (caret or mouse), above it when possible; grow or shrink smoothly while
    /// shown. Calls: NSAnimationContext, DispatchQueue (auto-hide). Needs: a global point.
    func show(_ text: String, nearGlobal p: CGPoint, autoHide: TimeInterval? = nil) {
        // wrapped at the bubble's width, three lines at most: live words keep the newest
        let room = Self.maxWidth - 2 * Self.padX
        label.stringValue = Self.newest(text, width: room, lines: 3)
        label.preferredMaxLayoutWidth = room
        let size = label.cell?.cellSize(forBounds: NSRect(x: 0, y: 0, width: room, height: 400)) ?? label.intrinsicContentSize
        let textW = min(room, ceil(size.width)), textH = ceil(size.height)
        let w = min(Self.maxWidth, textW + 2 * Self.padX), h = textH + 2 * Self.padY
        glass.cornerRadius = min(h / 2, 20)  // a capsule for one line
        label.frame = NSRect(x: Self.padX, y: Self.padY, width: w - 2 * Self.padX, height: textH)
        let primaryH = CGDisplayBounds(CGMainDisplayID()).height
        var gy = p.y - h - 10
        if gy < 30 { gy = p.y + 28 }
        let target = NSRect(x: p.x, y: primaryH - gy - h, width: w, height: h)
        let reduce = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        if isVisible && alphaValue > 0 {
            NSAnimationContext.runAnimationGroup { ctx in
                ctx.duration = reduce ? 0 : 0.16
                ctx.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.8, 0.2, 1)
                animator().setFrame(target, display: true)
                animator().alphaValue = 1
            }
        } else {
            setFrame(target, display: true)
            alphaValue = reduce ? 1 : 0
            orderFrontRegardless()
            if !reduce {
                NSAnimationContext.runAnimationGroup { ctx in ctx.duration = 0.18; animator().alphaValue = 1 }
            }
        }
        hideWork?.cancel()
        if let s = autoHide {
            let w = DispatchWorkItem { [weak self] in self?.hide() }
            hideWork = w
            DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: w)
        }
    }

    /// The end of `text` that fits in `lines` wrapped lines, with "…" where older words were dropped
    /// (dictation's live words grow at the end). Calls: NSAttributedString.boundingRect. Needs: nothing.
    static func newest(_ text: String, width: CGFloat, lines: Int) -> String {
        let attrs: [NSAttributedString.Key: Any] = [.font: font]
        let lineH = ceil(font.ascender - font.descender + font.leading)
        let fits = { (s: String) -> Bool in
            NSAttributedString(string: s, attributes: attrs)
                .boundingRect(with: NSSize(width: width, height: 1000), options: [.usesLineFragmentOrigin]).height <= lineH * CGFloat(lines) + 1
        }
        if fits(text) { return text }
        let words = text.split(separator: " ", omittingEmptySubsequences: true).map(String.init)
        var lo = 1, hi = words.count - 1  // how many leading words to drop
        while lo < hi {
            let mid = (lo + hi) / 2
            if fits("…" + words[mid...].joined(separator: " ")) { hi = mid } else { lo = mid + 1 }
        }
        return "…" + words[lo...].joined(separator: " ")
    }

    /// Fade out and hide. Calls: NSAnimationContext, orderOut. Needs: nothing.
    func hide() {
        hideWork?.cancel()
        guard isVisible else { return }
        if NSWorkspace.shared.accessibilityDisplayShouldReduceMotion { orderOut(nil); return }
        NSAnimationContext.runAnimationGroup({ ctx in ctx.duration = 0.16; animator().alphaValue = 0 }) { [weak self] in
            guard let self, self.alphaValue == 0 else { return }
            self.orderOut(nil)
        }
    }
}

// MARK: - Permission prompt (Phase 6, BUILD.md 17.3)

/// Agent permission prompt (permission.request): Allow once / Always allow / Not now.
/// Calls: NSButton actions. Needs: request id, title, detail; allowAlways is false for destructive actions.
final class PromptPanel: NonActivatingPanel {
    let requestId: String
    var onDecision: ((String) -> Void)?

    /// Build the prompt and its buttons (Allow once is the default). Calls: NSTextField, NSButton. Needs: the request fields.
    init(requestId: String, title: String, detail: String, allowAlways: Bool) {
        self.requestId = requestId
        super.init(rect: NSRect(x: 0, y: 0, width: 380, height: 150), closable: false)
        let bg = NSVisualEffectView()
        bg.material = .hudWindow
        bg.state = .active
        bg.wantsLayer = true
        bg.layer?.cornerRadius = 12
        contentView = bg
        let t = NSTextField(labelWithString: title)
        t.font = NSFont.systemFont(ofSize: 14, weight: .semibold)
        t.frame = NSRect(x: 16, y: 112, width: 348, height: 22)
        let d = NSTextField(wrappingLabelWithString: detail)
        d.font = NSFont.systemFont(ofSize: 12)
        d.frame = NSRect(x: 16, y: 50, width: 348, height: 58)
        d.maximumNumberOfLines = 4
        bg.addSubview(t)
        bg.addSubview(d)
        var x: CGFloat = 380 - 16
        /// Add one decision button right-to-left. Calls: NSButton. Needs: nothing.
        func add(_ title: String, _ decision: String, key: String = "") {
            let b = NSButton(title: title, target: self, action: #selector(tap(_:)))
            b.identifier = NSUserInterfaceItemIdentifier(decision)
            b.bezelStyle = .rounded
            b.keyEquivalent = key
            b.sizeToFit()
            x -= b.frame.width
            b.frame.origin = NSPoint(x: x, y: 12)
            x -= 8
            bg.addSubview(b)
        }
        add("Allow once", "once", key: "\r")
        if allowAlways { add("Always allow", "always") }
        add("Not now", "deny")
    }

    /// A button was pressed: report its decision and hide. Calls: onDecision. Needs: nothing.
    @objc private func tap(_ sender: NSButton) {
        onDecision?(sender.identifier?.rawValue ?? "deny")
        orderOut(nil)
    }

    /// Show at the display's top-right. Calls: CGDisplayBounds, orderFrontRegardless. Needs: the display.
    func present(onDisplay d: DisplayGeometry?) {
        let primaryH = CGDisplayBounds(CGMainDisplayID()).height
        if let d {
            setFrameOrigin(NSPoint(x: d.x + d.width - frame.width - 24, y: primaryH - (d.y + 50) - frame.height))
        }
        orderFrontRegardless()
    }
}

// MARK: - Agent job status card (Phase 6, BUILD.md 17.1)

/// Agent job card (job.update): state, last steps, result, Stop/Retry button, follow-up field.
/// Calls: NSTextField, NSButton. Needs: job updates from the brain.
final class JobPanel: NonActivatingPanel, NSTextFieldDelegate {
    let jobId: String
    var onControl: ((String, String, String) -> Void)?  // job_id, action, text
    private let titleLabel = NSTextField(labelWithString: "")
    private let steps = NSTextField(wrappingLabelWithString: "")
    private let followUp = NSTextField()
    private let stopButton: NSButton

    /// Build the card. Calls: NSVisualEffectView, NSTextField, NSButton. Needs: the job id.
    init(jobId: String) {
        self.jobId = jobId
        stopButton = NSButton(title: "Stop", target: nil, action: nil)
        super.init(rect: NSRect(x: 0, y: 0, width: 340, height: 200))
        let bg = NSVisualEffectView()
        bg.material = .hudWindow
        bg.state = .active
        bg.wantsLayer = true
        bg.layer?.cornerRadius = 12
        contentView = bg
        titleLabel.font = NSFont.systemFont(ofSize: 13, weight: .semibold)
        titleLabel.frame = NSRect(x: 14, y: 168, width: 250, height: 20)
        steps.font = NSFont.systemFont(ofSize: 12)
        steps.textColor = .secondaryLabelColor
        steps.frame = NSRect(x: 14, y: 46, width: 312, height: 118)
        steps.maximumNumberOfLines = 8
        followUp.placeholderString = "Follow up..."
        followUp.frame = NSRect(x: 14, y: 12, width: 240, height: 24)
        followUp.delegate = self
        stopButton.target = self
        stopButton.action = #selector(stop)
        stopButton.bezelStyle = .rounded
        stopButton.frame = NSRect(x: 262, y: 10, width: 66, height: 28)
        [titleLabel, steps, followUp, stopButton].forEach { bg.addSubview($0) }
    }

    /// Takes focus for the follow-up field. Calls: nothing. Needs: nothing.
    override var canBecomeKey: Bool { true }

    /// Stop button -> job.control stop. Calls: onControl. Needs: nothing.
    @objc private func stop() { onControl?(jobId, "stop", "") }

    /// Enter in the follow-up field -> job.control follow_up. Calls: onControl. Needs: nothing.
    func control(_ control: NSControl, textView: NSTextView, doCommandBy sel: Selector) -> Bool {
        if sel == #selector(NSResponder.insertNewline(_:)) {
            let t = followUp.stringValue.trimmingCharacters(in: .whitespaces)
            if !t.isEmpty { onControl?(jobId, "follow_up", t); followUp.stringValue = "" }
            return true
        }
        return false
    }

    /// Show state, last 7 steps and result; Stop becomes Retry after failure; appears bottom-right. Calls: setFrameOrigin. Needs: a JobUpdate.
    func update(_ u: JobUpdate) {
        let stateText = ["running": "Working on", "waiting": "Waiting", "done": "Done", "failed": "Failed", "stopped": "Stopped", "queued": "Queued"][u.state] ?? u.state
        titleLabel.stringValue = "\(stateText): \(u.title)"
        var lines = u.steps.suffix(7).map { "- \($0)" }
        if let r = u.result, !r.isEmpty { lines.append(r) }
        steps.stringValue = lines.joined(separator: "\n")
        stopButton.title = (u.state == "failed" || u.state == "stopped") ? "Retry" : "Stop"
        stopButton.action = (u.state == "failed" || u.state == "stopped") ? #selector(retry) : #selector(stop)
        if !isVisible, let s = NSScreen.main {
            let f = s.visibleFrame
            setFrameOrigin(NSPoint(x: f.maxX - frame.width - 24, y: f.minY + 24))
            orderFrontRegardless()
        }
    }

    /// Retry button -> job.control retry. Calls: onControl. Needs: nothing.
    @objc private func retry() { onControl?(jobId, "retry", "") }
}
