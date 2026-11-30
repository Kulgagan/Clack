// MenuBarController.swift: the menu bar icon and menu, plus the eval capture debug tool.
//
// Calls: NSStatusBar / NSMenu, AppDelegate (openHome, showOnboarding, setProfile), NSAlert, RecordingVisibility,
//     EvalCapture (AXSnapshot, ScreenCapture, AX.focusedWindowTitle), NSWorkspace.
// Needs: the AppDelegate.
// Used by: App/AppDelegate.swift (status text from brain status messages, profile checkmarks).

import AppKit
import ClackCore

/// Menu bar item: status line, Open Home, Profile, Show in Screen Recordings, Permissions, Debug, Quit. Calls: see the file header. Needs: the AppDelegate.
final class MenuBarController: NSObject {
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private let statusLine = NSMenuItem(title: "Starting...", action: nil, keyEquivalent: "")
    private let balanced = NSMenuItem(title: "Balanced (Qwen3.5-9B)", action: #selector(pickBalanced), keyEquivalent: "")
    private let quality = NSMenuItem(title: "Quality (Qwen3.8-27B)", action: #selector(pickQuality), keyEquivalent: "")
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
        let profile = NSMenuItem(title: "Profile", action: nil, keyEquivalent: "")
        let pm = NSMenu()
        balanced.target = self
        quality.target = self
        pm.addItem(balanced)
        pm.addItem(quality)
        profile.submenu = pm
        m.addItem(profile)
        inRecordings.target = self
        inRecordings.state = RecordingVisibility.shown ? .on : .off
        m.addItem(inRecordings)
        m.addItem(withTitle: "Permissions and setup...", action: #selector(onboarding), keyEquivalent: "").target = self
        let debug = NSMenuItem(title: "Debug", action: nil, keyEquivalent: "")
        let dm = NSMenu()
        dm.addItem(withTitle: "Capture eval sample", action: #selector(captureEval), keyEquivalent: "").target = self
        dm.addItem(withTitle: "Open brain log", action: #selector(openLog), keyEquivalent: "").target = self
        debug.submenu = dm
        m.addItem(debug)
        m.addItem(.separator())
        m.addItem(withTitle: "Quit Clack", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.menu = m
    }

    /// Show a status line (brain state / errors). Calls: nothing. Needs: nothing.
    func setStatus(_ s: String) { statusLine.title = s }

    /// Tick the active profile. Calls: nothing. Needs: hello.ack from the brain.
    func setProfile(_ p: String, models: [String]) {
        balanced.state = p == "balanced" ? .on : .off
        quality.state = p == "quality" ? .on : .off
    }

    /// Calls: AppDelegate.openHome. Needs: nothing.
    @objc private func openHome() { app?.openHome() }
    /// Calls: AppDelegate.showOnboarding. Needs: nothing.
    @objc private func onboarding() { app?.showOnboarding() }
    /// Calls: AppDelegate.setProfile("balanced"). Needs: nothing.
    @objc private func pickBalanced() { app?.setProfile("balanced") }
    /// Confirm, then switch to Quality (with the sysctl guidance). Calls: NSAlert, AppDelegate.setProfile("quality"). Needs: nothing.
    @objc private func pickQuality() {
        let a = NSAlert()
        a.messageText = "Switch to the Quality profile?"
        a.informativeText = """
        This loads Qwen3.8-27B (about 15 to 18 GB) instead of the 9B. On a 24 GB Mac, close heavy apps first. \
        Clack refuses to switch if macOS reports memory pressure.

        Optional, at your own risk: raise the GPU wired memory limit until the next reboot with
          sudo sysctl iogpu.wired_limit_mb=19456
        Never go above 19456 on this machine. Use 0 to restore the default. Clack never runs sudo itself.
        """
        a.addButton(withTitle: "Switch")
        a.addButton(withTitle: "Cancel")
        NSApp.activate(ignoringOtherApps: true)
        if a.runModal() == .alertFirstButtonReturn { app?.setProfile("quality") }
    }

    /// Let QuickTime, Zoom and other recorders see Clack, or hide it from them. Calls: RecordingVisibility.set. Needs: nothing.
    @objc private func toggleRecordings() {
        RecordingVisibility.set(!RecordingVisibility.shown)
        inRecordings.state = RecordingVisibility.shown ? .on : .off
    }

    /// Calls: EvalCapture.capture. Needs: nothing.
    @objc private func captureEval() { EvalCapture.capture() }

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
        let (els, _) = AXSnapshot.capture(pid: pid, display: d, budget: 1.0, maxElements: 800)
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
