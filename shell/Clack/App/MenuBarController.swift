// MenuBarController.swift: the menu bar icon and menu, plus the eval capture debug tool.
//
// Calls: NSStatusBar / NSMenu, AppDelegate (openHome, showOnboarding), RecordingVisibility,
//     EvalCapture (AXSnapshot, ScreenCapture, AX.focusedWindowTitle), NSWorkspace.
// Needs: the AppDelegate.
// Used by: App/AppDelegate.swift (status text from brain status messages).

import AppKit
import ClackCore

/// Menu bar item: status line, Open Home, Show in Screen Recordings, Permissions, Debug, Quit. Calls: see the file header. Needs: the AppDelegate.
final class MenuBarController: NSObject {
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private let statusLine = NSMenuItem(title: "Starting...", action: nil, keyEquivalent: "")
    private let inRecordings = NSMenuItem(title: "Show Clack in Screen Recordings", action: #selector(toggleRecordings), keyEquivalent: "")
    private weak var app: AppDelegate?

    /// Build the menu. Calls: NSStatusBar, NSMenu. Needs: the AppDelegate.
    init(app: AppDelegate) {
        self.app = app
        super.init()
        if let b = item.button {
            b.image = NSImage(systemSymbolName: "cursorarrow.rays", accessibilityDescription: "Clack")
            b.image?.isTemplate = true
        }
        let m = NSMenu()
        statusLine.isEnabled = false
        m.addItem(statusLine)
        m.addItem(.separator())
        m.addItem(withTitle: "Open Home", action: #selector(openHome), keyEquivalent: "h").target = self
        inRecordings.target = self
        inRecordings.state = RecordingVisibility.shown ? .on : .off
        m.addItem(inRecordings)
        m.addItem(withTitle: "Permissions and setup...", action: #selector(onboarding), keyEquivalent: "").target = self
        let debug = NSMenuItem(title: "Debug", action: nil, keyEquivalent: "")
        let dm = NSMenu()
        dm.addItem(withTitle: "Capture eval sample", action: #selector(captureEval), keyEquivalent: "").target = self
        dm.addItem(withTitle: "Open brain log", action: #selector(openLog), keyEquivalent: "").target = self
        debug.submenu = dm
        m.addItem(withTitle: "Save a bug report...", action: #selector(bugReport), keyEquivalent: "").target = self
        m.addItem(debug)
        m.addItem(.separator())
        m.addItem(withTitle: "Quit Clack", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.menu = m
    }

    /// Show a status line (brain state / errors). Calls: nothing. Needs: nothing.
    func setStatus(_ s: String) { statusLine.title = s }

    /// Calls: AppDelegate.openHome. Needs: nothing.
    @objc private func openHome() { app?.openHome() }
    /// Calls: AppDelegate.showOnboarding. Needs: nothing.
    @objc private func onboarding() { app?.showOnboarding() }
    /// Let QuickTime, Zoom and other recorders see Clack, or hide it from them. Calls: RecordingVisibility.set. Needs: nothing.
    @objc private func toggleRecordings() {
        RecordingVisibility.set(!RecordingVisibility.shown)
        inRecordings.state = RecordingVisibility.shown ? .on : .off
    }

    /// Calls: EvalCapture.capture. Needs: nothing.
    @objc private func captureEval() { EvalCapture.capture() }

    /// Put what helps to find a mistake into a zip in Downloads, and show it. Calls: BugReport.save, AppDelegate.
    @objc private func bugReport() {
        BugReport.save(connected: app?.client.connected ?? false) { [weak self] file in
            if let file { NSWorkspace.shared.activateFileViewerSelecting([file]) } else {
                self?.app?.turns.showError("The bug report could not be saved. Is there space left on this Mac?")
            }
        }
    }

    /// Open ~/Library/Logs/Clack/brain.log. Calls: NSWorkspace.open. Needs: nothing.
    @objc private func openLog() {
        let f = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Clack/brain.log")
        NSWorkspace.shared.open(f)
    }
}

/// Debug: save F + the AX snapshot + metadata for the pointing eval (BUILD.md 20.4).
/// Writes <stamp>.jpg and <stamp>.json to bench/fixtures/pointing/raw (or CLACK_EVAL_DIR) for
/// bench/make_pointing_set.py. Calls: AXSnapshot.capture, ScreenCapture.capture, AX.focusedWindowTitle.
/// Needs: Screen Recording and Accessibility permission.
enum EvalCapture {
    /// Capture the display under the mouse plus its AX elements and metadata. Calls: see above. Needs: nothing else.
    static func capture() {
        guard let d = Displays.displayUnderMouse() else { return }
        let front = NSWorkspace.shared.frontmostApplication
        let pid = front?.processIdentifier ?? 0
        let dir: URL = {
            if let env = ProcessInfo.processInfo.environment["CLACK_EVAL_DIR"] { return URL(fileURLWithPath: env) }
            if let p = Bundle.main.object(forInfoDictionaryKey: "ClackBrainProject") as? String {
                return URL(fileURLWithPath: p).deletingLastPathComponent().appendingPathComponent("bench/fixtures/pointing/raw")
            }
            return FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Clack/eval")
        }()
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
        let els = AXSnapshot.capture(pid: pid, display: d, budget: 1.0, maxElements: 800).elements
        Task {
            guard let shot = try? await ScreenCapture.capture(displayId: d.id, quality: 0.92) else { return }
            try? shot.jpeg.write(to: dir.appendingPathComponent("\(stamp).jpg"))
            let meta: [String: Any] = [
                "app": front?.localizedName ?? "", "bundle_id": front?.bundleIdentifier ?? "",
                "window": AX.focusedWindowTitle(pid: pid), "display": ["id": d.id, "size_pt": [d.width, d.height], "scale": d.scale],
                "w_px": shot.wPx, "h_px": shot.hPx,
                "elements": els.map { ["id": $0.id, "role": $0.role, "title": $0.title, "description": $0.description,
                                       "value": $0.value, "frame": $0.frame] },
            ]
            if let data = try? JSONSerialization.data(withJSONObject: meta, options: [.prettyPrinted]) {
                try? data.write(to: dir.appendingPathComponent("\(stamp).json"))
            }
            await MainActor.run { _ = NSSound(named: "Tink")?.play() }
        }
    }
}
