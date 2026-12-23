// HomeWindow.swift: the native window that hosts the Home UI.
//
// Calls: WKWebView (loads the brain's /home page), WebAssets (clack:// scheme),
//     NSWorkspace.open (external links).
// Needs: the Home URL with token, sent by the brain as home.url (brain/clack_brain/server.py).
// Used by: App/AppDelegate.swift (menu bar "Open Home" and the Control+Command+A hotkey).

import AppKit
import WebKit

/// Home window (BUILD.md Phase 5). A normal window whose UI is served by the
/// brain at http://127.0.0.1:<port>/home (history, settings, memory,
/// debug). Keeping the UI in the brain lets it read state directly.
final class HomeWindow: NSObject, WKNavigationDelegate {
    private var window: NSWindow?
    private var web: WKWebView?
    private var loadedURL: URL?

    /// Create the window on first use, load (or refresh) the Home page and bring it to front.
    /// Brand.dress makes the titlebar transparent over the paper colour so the page runs edge to edge.
    /// Calls: Brand.dress, WKWebView.load / evaluateJavaScript("window.refresh()"), NSApp.activate.
    /// Needs: the home.url from the brain.
    func show(url: URL) {
        if window == nil {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1040, height: 720),
                             styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
            w.title = "Clack"
            Brand.dress(w)
            w.isReleasedWhenClosed = false
            w.minSize = NSSize(width: 720, height: 480)
            let cfg = WKWebViewConfiguration()
            cfg.setURLSchemeHandler(WebAssets.shared, forURLScheme: WebAssets.scheme)
            let v = WKWebView(frame: .zero, configuration: cfg)
            v.underPageBackgroundColor = Brand.paperNS  // rubber-band overscroll shows paper, not white
            v.navigationDelegate = self
            w.contentView = v
            w.center()
            w.setFrameAutosaveName("ClackHome")
            window = w
            web = v
        }
        if loadedURL != url {
            loadedURL = url
            web?.load(URLRequest(url: url))
        } else {
            web?.evaluateJavaScript("window.refresh && window.refresh()", completionHandler: nil)
        }
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
    }

    /// The brain was started again and has another address and token: an open window goes there too, unless something typed in it is not
    /// saved yet (that can still be copied). Calls: WKWebView.evaluateJavaScript("window.unsaved()") / load.
    func follow(url: URL) {
        guard let web, let window, window.isVisible, loadedURL != url else { return }
        web.evaluateJavaScript("!!(window.unsaved && window.unsaved())") { [weak self] unsaved, _ in
            guard unsaved as? Bool != true else { return }
            self?.loadedURL = url
            web.load(URLRequest(url: url))
        }
    }

    /// Keep navigation on 127.0.0.1; open other http(s) links in the default browser.
    /// Calls: NSWorkspace.open. Needs: nothing.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        // keep navigation on the local Home server; open anything else in the browser
        if let u = action.request.url, u.host != "127.0.0.1", u.scheme == "http" || u.scheme == "https" {
            NSWorkspace.shared.open(u)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }
}
