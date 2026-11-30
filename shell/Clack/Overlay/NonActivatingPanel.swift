// NonActivatingPanel.swift: the base for Clack's small interactive windows, and for the ones that show a web page.
//
// Calls: AppKit (NSPanel, NSVisualEffectView), WebKit (WKWebView, WKUserContentController), WebAssets.
// Needs: nothing.
// Used by: CardPanel, TextBoxPanel, PromptPanel, JobPanel (NonActivatingPanel); Scene3DPanel and DiagramPanel
//     (WebPanel).

import AppKit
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
        sharingType = RecordingVisibility.sharingType
        isReleasedWhenClosed = false
    }

    /// The frosted HUD card the cards, prompts and boxes sit on. Calls: NSVisualEffectView. Needs: the corner radius.
    static func hudBackground(cornerRadius: CGFloat) -> NSVisualEffectView {
        let bg = NSVisualEffectView()
        bg.material = .hudWindow
        bg.state = .active
        bg.wantsLayer = true
        bg.layer?.cornerRadius = cornerRadius
        return bg
    }
}

/// A resizable floating panel showing one of the bundled web pages (scene3d.html, diagram.html). The page
/// posts {type: ...} messages to the "clack" handler; "ready" runs the JavaScript queued while it loaded,
/// and every other message goes to `received`.
/// Calls: WebAssets, WeakHandler, WKWebView. Needs: the page's file name and the panel's first size.
class WebPanel: NonActivatingPanel, WKScriptMessageHandler {
    let web: WKWebView
    private(set) var ready = false
    private var pending: [String] = []

    /// Create the web view and load the page. Calls: WebAssets.configuration / url, WeakHandler. Needs: the page name.
    init(page: String, size: NSSize) {
        let cfg = WebAssets.configuration()
        let ucc = WKUserContentController()
        cfg.userContentController = ucc
        web = WKWebView(frame: NSRect(origin: .zero, size: size), configuration: cfg)
        super.init(rect: NSRect(origin: .zero, size: size), resizable: true)
        ucc.add(WeakHandler(self), name: "clack")
        level = .floating
        contentView = web
        web.load(URLRequest(url: WebAssets.url(page)))
    }

    /// Run JavaScript now, or once the page reports ready. Calls: WKWebView.evaluateJavaScript. Needs: nothing.
    func call(_ js: String) {
        if ready { web.evaluateJavaScript(js, completionHandler: nil) } else { pending.append(js) }
    }

    /// A message from the page: "ready" flushes the queued JavaScript, anything else goes to `received`.
    /// Calls: received. Needs: nothing.
    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
        if type == "ready" {
            ready = true
            pending.forEach { web.evaluateJavaScript($0, completionHandler: nil) }
            pending.removeAll()
        } else {
            received(type, body)
        }
    }

    /// The page's other messages (a click, close). Subclasses handle them. Calls: nothing. Needs: nothing.
    func received(_ type: String, _ body: [String: Any]) {}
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
