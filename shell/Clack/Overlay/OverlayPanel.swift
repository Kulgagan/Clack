// OverlayPanel.swift: per-display transparent overlay (drawings web view + captions).
//
// Calls: WKWebView loading clack://local/overlay.html (WebAssets; rough.js drawings run
//     in Resources/web/overlay.html), CaptionView, NSAnimationContext.
// Needs: the screen it covers; drawings are driven by JavaScript calls (`overlay.*`).
// Used by: Overlay/OverlayManager.swift (one panel per display; js(...) for drawings,
//     showCaption / hideCaption). FlippedView is also used by BuddyPanel.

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

    /// Create a borderless, click-through, all-Spaces panel over the screen (other recorders see it per RecordingVisibility),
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
        sharingType = RecordingVisibility.sharingType  // Clack's own screenshot excludes it regardless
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

    /// Show the current sentence as a caption, paged and timed to the voice. Calls: CaptionView.show.
    /// Needs: speech.sentence_start's word timings (optional).
    func showCaption(_ text: String, wordMs: [Int]? = nil, durationMs: Int? = nil) {
        // sit above the Dock (or the bottom edge) wherever it is on this screen
        let dock = screen.map { $0.visibleFrame.minY - $0.frame.minY } ?? 0
        caption.show(text: text, wordMs: wordMs, durationMs: durationMs, in: content.bounds, bottomInset: dock + 36)
    }

    /// Fade the caption out. Calls: CaptionView.fadeOut. Needs: nothing.
    func hideCaption() { caption.fadeOut() }
}

/// NSView with a top-left origin (matches display-local coordinates). Calls: nothing. Needs: nothing.
final class FlippedView: NSView {
    /// Top-left origin. Calls: nothing. Needs: nothing.
    override var isFlipped: Bool { true }
}

