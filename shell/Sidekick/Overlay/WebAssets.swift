import Foundation
import UniformTypeIdentifiers
import WebKit

/// Serves Resources/web/* under sidekick://local/<file> so ES modules and fonts
/// load offline with correct MIME types (file:// module loading is unreliable).
final class WebAssets: NSObject, WKURLSchemeHandler {
    static let scheme = "sidekick"
    static let shared = WebAssets()

    static var directory: URL {
        if let env = ProcessInfo.processInfo.environment["SIDEKICK_WEB_DIR"] { return URL(fileURLWithPath: env) }
        if let u = Bundle.main.url(forResource: "web", withExtension: nil) { return u }
        // swift run during development: Sidekick/Overlay/WebAssets.swift -> Sidekick/Resources/web
        return URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Resources/web")
    }

    static func url(_ file: String) -> URL { URL(string: "\(scheme)://local/\(file)")! }

    static func configuration() -> WKWebViewConfiguration {
        let cfg = WKWebViewConfiguration()
        cfg.setURLSchemeHandler(shared, forURLScheme: scheme)
        cfg.suppressesIncrementalRendering = false
        return cfg
    }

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

    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}
