// Offscreen renders of laid-out diagrams for a manual look (the 2D stand-in for 3D models).
// Loads shell/Clack/Resources/web/diagram.html in a WKWebView at the size DiagramPanel would use,
// loads each diagram.show JSON (from bench/diagram_speed.py) and snapshots it to PNG. With --focus
// it also highlights the second box, as [FOCUS] would during a walkthrough.
//
// Usage: swift bench/render_diagrams.swift bench/results/diagrams/<run> [--focus]
import AppKit
import UniformTypeIdentifiers
import WebKit

let args = CommandLine.arguments
guard args.count > 1 else { print("usage: render_diagrams.swift <diagram dir> [--focus]"); exit(1) }
let dir = URL(fileURLWithPath: args[1])
let focusSecond = args.contains("--focus")
let webDir = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("shell/Clack/Resources/web")

/// Serves Resources/web like the app's WebAssets scheme handler.
final class Assets: NSObject, WKURLSchemeHandler {
    func webView(_ webView: WKWebView, start task: WKURLSchemeTask) {
        let name = task.request.url!.path.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        guard let data = try? Data(contentsOf: webDir.appendingPathComponent(name)) else {
            task.didFailWithError(NSError(domain: "x", code: 404)); return
        }
        let ext = (name as NSString).pathExtension
        let mime = ext == "html" ? "text/html" : (UTType(filenameExtension: ext)?.preferredMIMEType ?? "application/octet-stream")
        task.didReceive(HTTPURLResponse(url: task.request.url!, statusCode: 200, httpVersion: nil, headerFields: ["Content-Type": mime])!)
        task.didReceive(data)
        task.didFinish()
    }
    func webView(_ webView: WKWebView, stop task: WKURLSchemeTask) {}
}

/// The panel size DiagramPanel.fit picks (keep in step with shell/Clack/Overlay/DiagramPanel.swift).
func fit(_ w: Double, _ h: Double, map: Bool) -> CGSize {
    let W = w + 16, H = h + 44 + 8
    let k = map ? min(1, 1040 / W, 680 / H) : min(1, 760 / W, 560 / H)
    return CGSize(width: max(380, (W * k).rounded()), height: max(280, (H * k).rounded()))
}

final class Renderer: NSObject, WKScriptMessageHandler {
    let web: WKWebView
    let window: NSWindow
    var files: [URL]
    var ready = false

    init(files: [URL]) {
        self.files = files
        let cfg = WKWebViewConfiguration()
        cfg.setURLSchemeHandler(Assets(), forURLScheme: "clack")
        let ucc = WKUserContentController()
        cfg.userContentController = ucc
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1040, height: 680), configuration: cfg)
        window = NSWindow(contentRect: NSRect(x: -3000, y: -3000, width: 1040, height: 680), styleMask: [.borderless], backing: .buffered, defer: false)
        super.init()
        ucc.add(self, name: "clack")
        window.contentView = web
        window.orderFrontRegardless()
        web.load(URLRequest(url: URL(string: "clack://local/diagram.html")!))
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
        guard let data = try? Data(contentsOf: f), let json = String(data: data, encoding: .utf8),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let w = obj["width"] as? Double, let h = obj["height"] as? Double else { next(); return }
        let shape = obj["shape"] as? String ?? ""
        let size = fit(w, h, map: shape == "lanes" || shape == "flow")
        window.setContentSize(size)
        web.frame = NSRect(origin: .zero, size: size)
        let second = ((obj["boxes"] as? [[String: Any]])?.dropFirst().first?["id"] as? String) ?? ""
        let focusJS = focusSecond ? "window.diagram.focus(\(String(data: try! JSONSerialization.data(withJSONObject: [second]), encoding: .utf8)!.dropFirst().dropLast()));" : ""
        web.evaluateJavaScript("window.diagram.load(\(json), {still: true}); \(focusJS) true") { _, err in
            if let err { print("\(f.lastPathComponent): \(err)") }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) {  // drawn still: no draw-in offscreen
                let c = WKSnapshotConfiguration()
                self.web.takeSnapshot(with: c) { img, err in
                    if let img, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
                       let png = rep.representation(using: .png, properties: [:]) {
                        let out = f.deletingPathExtension().appendingPathExtension(focusSecond ? "focus.png" : "png")
                        try? png.write(to: out)
                        print("rendered \(out.lastPathComponent) \(Int(size.width))x\(Int(size.height))")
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
let files = ((try? FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? [])
    .filter { $0.pathExtension == "json" && $0.lastPathComponent != "rows.json" }.sorted { $0.path < $1.path }
let renderer = Renderer(files: files)
DispatchQueue.main.asyncAfter(deadline: .now() + 120) { print("timeout"); exit(2) }
app.run()
