// WebAssets.swift: serves the bundled web files to every WKWebView.
//
// Calls: WebKit WKURLSchemeHandler, UniformTypeIdentifiers (MIME types).
// Needs: Resources/web/ (overlay.html, scene3d.html, rough.js, Three.js, Caveat font) in
//     the app bundle, or SIDEKICK_WEB_DIR / the source tree during development.
// Used by: Overlay/OverlayPanel.swift, Overlay/Panels.swift (3D panel), Home/HomeWindow.swift.

import Foundation
import UniformTypeIdentifiers
import WebKit

/// Serves Resources/web/* under sidekick://local/<file> so ES modules and fonts
/// load offline with correct MIME types (file:// module loading is unreliable).
final class WebAssets: NSObject, WKURLSchemeHandler {
    static let scheme = "sidekick"
    static let shared = WebAssets()

    /// Folder holding the web files. Calls: Bundle.main, ProcessInfo. Needs: nothing.
    static var directory: URL {
        if let env = ProcessInfo.processInfo.environment["SIDEKICK_WEB_DIR"] { return URL(fileURLWithPath: env) }
        if let u = Bundle.main.url(forResource: "web", withExtension: nil) { return u }
        // swift run during development: Sidekick/Overlay/WebAssets.swift -> Sidekick/Resources/web
        return URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Resources/web")
    }

    /// sidekick://local/<file> URL for a bundled file. Calls: nothing. Needs: nothing.
    static func url(_ file: String) -> URL { URL(string: "\(scheme)://local/\(file)")! }

    /// A WKWebView configuration with this scheme handler installed. Calls: WKWebViewConfiguration. Needs: nothing.
    static func configuration() -> WKWebViewConfiguration {
        let cfg = WKWebViewConfiguration()
        cfg.setURLSchemeHandler(shared, forURLScheme: scheme)
        cfg.suppressesIncrementalRendering = false
        return cfg
    }

    /// Answer a sidekick:// request with the file's bytes and MIME type (404 outside the folder).
    /// Calls: Data(contentsOf:), HTTPURLResponse, UTType. Needs: the web folder.
    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        guard let url = task.request.url else { return }
        let name = url.path.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let file = Self.directory.appendingPathComponent(name).standardizedFileURL
        guard file.path.hasPrefix(Self.directory.standardizedFileURL.path), let data = try? Data(contentsOf: file) else {
            task.didFailWithError(NSError(domain: "sidekick", code: 404))
            return
        }
        let mime: String
        switch file.pathExtension {
        case "js", "mjs": mime = "text/javascript"
        case "html": mime = "text/html"
        case "css": mime = "text/css"
        case "ttf": mime = "font/ttf"
        case "json": mime = "application/json"
        default: mime = UTType(filenameExtension: file.pathExtension)?.preferredMIMEType ?? "application/octet-stream"
        }
        let resp = HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1",
                                   headerFields: ["Content-Type": mime, "Access-Control-Allow-Origin": "*"])!
        task.didReceive(resp)
        task.didReceive(data)
        task.didFinish()
    }

    /// Nothing to cancel. Calls: nothing. Needs: nothing.
    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}
