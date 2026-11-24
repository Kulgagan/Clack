import AppKit
import SidekickCore
import WebKit

/// Base for interactive panels that never steal focus from the user's app.
class NonActivatingPanel: NSPanel {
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

final class CardPanel: NonActivatingPanel {
    let cardId: String
    var onClose: ((String) -> Void)?
    private var dismissWork: DispatchWorkItem?
    private var hovering = false
    private let titleLabel = NSTextField(labelWithString: "")
    private let bodyLabel = NSTextField(wrappingLabelWithString: "")
    private var tracking: NSTrackingArea?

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

    override func mouseEntered(with event: NSEvent) { hovering = true; dismissWork?.cancel() }
    override func mouseExited(with event: NSEvent) { hovering = false; scheduleDismiss(after: 6) }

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

    func scheduleDismiss(after seconds: TimeInterval) {
        dismissWork?.cancel()
        guard !hovering else { return }
        let w = DispatchWorkItem { [weak self] in self?.closeCard() }
        dismissWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: w)
    }

    func closeCard() {
        orderOut(nil)
        onClose?(cardId)
    }

    override func performClose(_ sender: Any?) { closeCard() }
}

// MARK: - 3D scene panel (BUILD.md 14.5)

final class Scene3DPanel: NonActivatingPanel, WKScriptMessageHandler {
    let web: WKWebView
    private(set) var sceneId: String?
    private var ready = false
    private var pending: [String] = []
    var onPartClicked: ((String, String) -> Void)?
    var onClosed: ((String) -> Void)?

    init() {
        let cfg = WebAssets.configuration()
        let ucc = WKUserContentController()
        cfg.userContentController = ucc
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 640, height: 480), configuration: cfg)
        super.init(rect: NSRect(x: 0, y: 0, width: 640, height: 480), resizable: true)
        ucc.add(WeakHandler(self), name: "sidekick")
        level = .floating
        title = "Sidekick 3D"
        contentView = web
        minSize = NSSize(width: 360, height: 280)
        web.load(URLRequest(url: WebAssets.url("scene3d.html")))
    }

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

    func focus(partId: String) { call("window.scene3d.focus(\(Self.quote(partId)))") }

    static func quote(_ s: String) -> String {
        let d = try? JSONSerialization.data(withJSONObject: [s])
        let a = d.flatMap { String(data: $0, encoding: .utf8) } ?? "[\"\"]"
        return String(a.dropFirst().dropLast())
    }

    private func call(_ js: String) {
        if ready { web.evaluateJavaScript(js, completionHandler: nil) } else { pending.append(js) }
    }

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

    override func close() {
        super.close()
        if let sid = sceneId { onClosed?(sid) }
    }
}

/// Avoid a retain cycle between WKUserContentController and its handler.
final class WeakHandler: NSObject, WKScriptMessageHandler {
    weak var target: WKScriptMessageHandler?
    init(_ t: WKScriptMessageHandler) { target = t }
    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage) {
        target?.userContentController(uc, didReceive: message)
    }
}

// MARK: - Typed question box (BUILD.md 13.1, double-tap Control)

final class TextBoxPanel: NonActivatingPanel, NSTextFieldDelegate {
    let field = NSTextField()
    var onSubmit: ((String) -> Void)?
    var onCancel: (() -> Void)?

    init() {
        super.init(rect: NSRect(x: 0, y: 0, width: 520, height: 56), closable: false)
        let bg = NSVisualEffectView()
        bg.material = .hudWindow
        bg.state = .active
        bg.wantsLayer = true
        bg.layer?.cornerRadius = 14
        contentView = bg
        field.placeholderString = "Ask Sidekick about your screen..."
        field.font = NSFont.systemFont(ofSize: 17)
        field.isBordered = false
        field.drawsBackground = false
        field.focusRingType = .none
        field.delegate = self
        field.frame = NSRect(x: 16, y: 14, width: 488, height: 28)
        bg.addSubview(field)
    }

    override var canBecomeKey: Bool { true }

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

final class BubblePanel: NSPanel {
    private let label = NSTextField(wrappingLabelWithString: "")
    private var hideWork: DispatchWorkItem?

    init() {
        super.init(contentRect: NSRect(x: 0, y: 0, width: 300, height: 40), styleMask: [.borderless, .nonactivatingPanel],
                   backing: .buffered, defer: false)
        isOpaque = false
        backgroundColor = .clear
        level = .screenSaver
        ignoresMouseEvents = true
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        sharingType = .none
        let bg = NSView()
        bg.wantsLayer = true
        bg.layer?.backgroundColor = NSColor.black.withAlphaComponent(0.8).cgColor
        bg.layer?.cornerRadius = 10
        contentView = bg
        label.font = NSFont.systemFont(ofSize: 13, weight: .medium)
        label.textColor = .white
        label.maximumNumberOfLines = 3
        label.lineBreakMode = .byTruncatingHead
        bg.addSubview(label)
    }

    override var canBecomeKey: Bool { false }

    /// Show near a global point (caret or mouse), above it when possible.
    func show(_ text: String, nearGlobal p: CGPoint, autoHide: TimeInterval? = nil) {
        label.stringValue = text
        let size = label.sizeThatFits(NSSize(width: 360, height: 80))
        let w = min(380, size.width + 24), h = size.height + 16
        setContentSize(NSSize(width: w, height: h))
        label.frame = NSRect(x: 12, y: 8, width: w - 24, height: size.height)
        let primaryH = CGDisplayBounds(CGMainDisplayID()).height
        var gy = p.y - h - 10
        if gy < 30 { gy = p.y + 28 }
        setFrameOrigin(NSPoint(x: p.x, y: primaryH - gy - h))
        orderFrontRegardless()
        hideWork?.cancel()
        if let s = autoHide {
            let w = DispatchWorkItem { [weak self] in self?.orderOut(nil) }
            hideWork = w
            DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: w)
        }
    }

    func hide() { hideWork?.cancel(); orderOut(nil) }
}

// MARK: - Permission prompt (Phase 6, BUILD.md 17.3)

final class PromptPanel: NonActivatingPanel {
    let requestId: String
    var onDecision: ((String) -> Void)?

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

    @objc private func tap(_ sender: NSButton) {
        onDecision?(sender.identifier?.rawValue ?? "deny")
        orderOut(nil)
    }

    func present(onDisplay d: DisplayGeometry?) {
        let primaryH = CGDisplayBounds(CGMainDisplayID()).height
        if let d {
            setFrameOrigin(NSPoint(x: d.x + d.width - frame.width - 24, y: primaryH - (d.y + 50) - frame.height))
        }
        orderFrontRegardless()
    }
}

// MARK: - Agent job status card (Phase 6, BUILD.md 17.1)

final class JobPanel: NonActivatingPanel, NSTextFieldDelegate {
    let jobId: String
    var onControl: ((String, String, String) -> Void)?  // job_id, action, text
    private let titleLabel = NSTextField(labelWithString: "")
    private let steps = NSTextField(wrappingLabelWithString: "")
    private let followUp = NSTextField()
    private let stopButton: NSButton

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

    override var canBecomeKey: Bool { true }

    @objc private func stop() { onControl?(jobId, "stop", "") }

    func control(_ control: NSControl, textView: NSTextView, doCommandBy sel: Selector) -> Bool {
        if sel == #selector(NSResponder.insertNewline(_:)) {
            let t = followUp.stringValue.trimmingCharacters(in: .whitespaces)
            if !t.isEmpty { onControl?(jobId, "follow_up", t); followUp.stringValue = "" }
            return true
        }
        return false
    }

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

    @objc private func retry() { onControl?(jobId, "retry", "") }
}
