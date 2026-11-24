// Offscreen renders of generated 3D scenes for a manual look (BUILD.md 20.5).
// Loads shell/Sidekick/Resources/web/scene3d.html in a WKWebView (same scheme
// handler as the app), loads each scene JSON and snapshots it to PNG.
//
// Usage: swift bench/render_scenes.swift bench/results/scenes/<run>
import AppKit
import UniformTypeIdentifiers
import WebKit

let args = CommandLine.arguments
guard args.count > 1 else { print("usage: render_scenes.swift <scene dir>"); exit(1) }
let sceneDir = URL(fileURLWithPath: args[1])
let webDir = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("shell/Sidekick/Resources/web")

final class Assets: NSObject, WKURLSchemeHandler {
    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        let name = task.request.url!.path.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let data = try? Data(contentsOf: webDir.appendingPathComponent(name)) else {
            task.didFailWithError(NSError(domain: "x", code: 404)); return
        }
        let ext = (name as NSString).pathExtension
        let mime = ext == "js" ? "text/javascript" : ext == "html" ? "text/html" : (UTType(filenameExtension: ext)?.preferredMIMEType ?? "application/octet-stream")
        task.didReceive(HTTPURLResponse(url: task.request.url!, statusCode: 200, httpVersion: nil, headerFields: ["Content-Type": mime])!)
        task.didReceive(data)
        task.didFinish()
    }
    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}

final class Renderer: NSObject, WKScriptMessageHandler {
    let web: WKWebView
    let window: NSWindow
    var files: [URL]
    var ready = false

    init(files: [URL]) {
        self.files = files
        let cfg = WKWebViewConfiguration()
        cfg.setURLSchemeHandler(Assets(), forURLScheme: "sidekick")
        let ucc = WKUserContentController()
        cfg.userContentController = ucc
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 800, height: 600), configuration: cfg)
        window = NSWindow(contentRect: NSRect(x: -3000, y: -3000, width: 800, height: 600), styleMask: [.borderless], backing: .buffered, defer: false)
        super.init()
        ucc.add(self, name: "sidekick")
        window.contentView = web
        window.orderFrontRegardless()
        web.load(URLRequest(url: URL(string: "sidekick://local/scene3d.html")!))
    }

    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage) {
        if let b = message.body as? [String: Any], b["type"] as? String == "ready", !ready {
            ready = true
            next()
        }
    }

    func next() {
        guard let f = files.first else { NSApp.terminate(nil); return }
        files.removeFirst()
        guard let json = try? String(contentsOf: f) else { next(); return }
        web.evaluateJavaScript("window.scene3d.load(\(json), 'render')") { _, err in
            if let err { print("\(f.lastPathComponent): \(err)") }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) {
                self.web.evaluateJavaScript("window.scene3d.snapshot()") { res, err in
                    if let s = res as? String, let comma = s.firstIndex(of: ","), let png = Data(base64Encoded: String(s[s.index(after: comma)...])) {
                        let out = f.deletingPathExtension().appendingPathExtension("png")
                        try? png.write(to: out)
                        print("rendered \(out.lastPathComponent)")
                    } else {
                        print("\(f.lastPathComponent): no render \(String(describing: err))")
                    }
                    self.next()
                }
            }
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
let files = ((try? FileManager.default.contentsOfDirectory(at: sceneDir, includingPropertiesForKeys: nil)) ?? [])
    .filter { $0.pathExtension == "json" && $0.lastPathComponent != "summary.json" }.sorted { $0.path < $1.path }
let renderer = Renderer(files: files)
DispatchQueue.main.asyncAfter(deadline: .now() + 120) { print("timeout"); exit(2) }
app.run()
