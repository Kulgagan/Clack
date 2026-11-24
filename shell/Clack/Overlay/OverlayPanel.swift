// OverlayPanel.swift: per-display transparent overlay (drawings web view + captions).
//
// Calls: WKWebView loading sidekick://local/overlay.html (WebAssets; rough.js drawings run
//     in Resources/web/overlay.html), CaptionView, NSAnimationContext.
// Needs: the screen it covers; drawings are driven by JavaScript calls (`overlay.*`).
// Used by: Overlay/OverlayManager.swift (one panel per display; js(...) for drawings,
//     showCaption / hideCaption). FlippedView is also used by BuddyPanel and Panels.swift.

import AppKit
import WebKit

/// One transparent, click-through panel per display (BUILD.md 13.1). Hosts the
/// drawing WKWebView, the buddy cursor and captions. Coordinates inside the
/// content view are display-local points with a top-left origin.
final class OverlayPanel: NSPanel {
    let displayId: UInt32
    let content = FlippedView()
    let web: WKWebView
    let caption = CaptionView()
    private(set) var webReady = false
    private var pendingJS: [String] = []

    /// Create a borderless, click-through, all-Spaces panel over the screen, hidden from capture,
    /// and load overlay.html. Calls: WebAssets.configuration / url, WKWebView.load. Needs: an NSScreen.
    init(screen: NSScreen, displayId: UInt32) {
        self.displayId = displayId
        let cfg = WebAssets.configuration()
        web = WKWebView(frame: .zero, configuration: cfg)
        super.init(contentRect: screen.frame, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        level = .screenSaver
        ignoresMouseEvents = true
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        isReleasedWhenClosed = false
        hidesOnDeactivate = false
        sharingType = .none  // never captured by other screen recorders either
        content.frame = NSRect(origin: .zero, size: screen.frame.size)
        content.wantsLayer = true
        contentView = content
        web.setValue(false, forKey: "drawsBackground")
        web.frame = content.bounds
        web.autoresizingMask = [.width, .height]
        content.addSubview(web)
        caption.isHidden = true
        content.addSubview(caption)
        web.navigationDelegate = navDelegate
        navDelegate.onLoad = { [weak self] in self?.flushJS() }
        web.load(URLRequest(url: WebAssets.url("overlay.html")))
        setFrame(screen.frame, display: false)
        orderFrontRegardless()
    }

    private let navDelegate = NavDelegate()

    /// Reports when overlay.html finished loading (to flush queued JS). Calls: onLoad. Needs: nothing.
    final class NavDelegate: NSObject, WKNavigationDelegate {
        var onLoad: (() -> Void)?
        /// Calls: onLoad. Needs: nothing.
        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { onLoad?() }
    }

    /// Never takes keyboard focus. Calls: nothing. Needs: nothing.
    override var canBecomeKey: Bool { false }
    /// Never becomes the main window. Calls: nothing. Needs: nothing.
    override var canBecomeMain: Bool { false }

    /// Follow a display resize / move. Calls: setFrame. Needs: the updated NSScreen.
    func reposition(to screen: NSScreen) {
        setFrame(screen.frame, display: true)
        content.frame = NSRect(origin: .zero, size: screen.frame.size)
    }

    /// Run JavaScript in overlay.html now, or queue it until the page has loaded. Calls: WKWebView.evaluateJavaScript. Needs: nothing.
    func js(_ script: String) {
        if webReady { web.evaluateJavaScript(script, completionHandler: nil) } else { pendingJS.append(script) }
    }

    /// Run queued JavaScript after load. Calls: WKWebView.evaluateJavaScript. Needs: nothing.
    private func flushJS() {
        webReady = true
        for s in pendingJS { web.evaluateJavaScript(s, completionHandler: nil) }
        pendingJS.removeAll()
    }

    /// Show the current sentence as a caption. Calls: CaptionView.set. Needs: nothing.
    func showCaption(_ text: String) {
        caption.set(text: text, in: content.bounds)
    }

    /// Fade the caption out. Calls: CaptionView.fadeOut. Needs: nothing.
    func hideCaption() { caption.fadeOut() }
}

/// NSView with a top-left origin (matches display-local coordinates). Calls: nothing. Needs: nothing.
final class FlippedView: NSView {
    /// Top-left origin. Calls: nothing. Needs: nothing.
    override var isFlipped: Bool { true }
}

/// Bottom-center caption pill: current sentence only, at most 2 lines (BUILD.md 13.4).
final class CaptionView: NSView {
    private let label = NSTextField(wrappingLabelWithString: "")

    /// Black rounded pill with a white, two-line, centered label. Calls: NSTextField. Needs: nothing.
    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.backgroundColor = NSColor.black.withAlphaComponent(0.72).cgColor
        layer?.cornerRadius = 14
        label.font = NSFont.systemFont(ofSize: 17, weight: .medium)
        label.textColor = .white
        label.alignment = .center
        label.maximumNumberOfLines = 2
        label.lineBreakMode = .byTruncatingTail
        addSubview(label)
    }

    /// Not used (no nibs). Calls: nothing. Needs: nothing.
    required init?(coder: NSCoder) { fatalError() }

    /// Set the text, size the pill to fit (max 900 pt) near the bottom center, fade in if hidden. Calls: NSAnimationContext. Needs: the panel bounds.
    func set(text: String, in bounds: NSRect) {
        label.stringValue = text
        let maxW = min(900, bounds.width - 80)
        let size = label.sizeThatFits(NSSize(width: maxW - 32, height: 200))
        let w = min(maxW, size.width + 32), h = min(68, size.height + 18)
        frame = NSRect(x: (bounds.width - w) / 2, y: bounds.height - h - 70, width: w, height: h)
        label.frame = NSRect(x: 16, y: (h - size.height) / 2, width: w - 32, height: size.height)
        if isHidden || alphaValue < 1 {
            alphaValue = 0
            isHidden = false
            NSAnimationContext.runAnimationGroup { $0.duration = 0.18; animator().alphaValue = 1 }
        }
    }

    /// Fade to transparent, then hide. Calls: NSAnimationContext. Needs: nothing.
    func fadeOut() {
        NSAnimationContext.runAnimationGroup({ $0.duration = 0.3; animator().alphaValue = 0 }) { [weak self] in
            if self?.alphaValue == 0 { self?.isHidden = true }
        }
    }
}
