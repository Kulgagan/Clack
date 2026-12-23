// AppDelegate.swift: wires the whole shell together at launch.
//
// Calls: BrainProcess (starts the Python brain), BrainClient (WebSocket), EventTap (hotkeys),
//     OverlayManager (buddy, drawings, panels), TurnController (turn logic), MenuBarController,
//     OnboardingWindow, HomeWindow, StartupStatus (setup and model progress for the first window),
//     SystemWatcher (sleep, sound output, memory, permissions taken away), Permissions, Displays.
// Needs: macOS permissions (Microphone, Screen Recording, Accessibility, Input Monitoring);
//     the brain at ../brain or bundled in Resources (or CLACK_BRAIN_URL / CLACK_BRAIN_TOKEN for a dev brain).
// Used by: App/main.swift.

import AppKit
import ClackCore

/// Application delegate that owns every long-lived shell object.
/// Calls: see the file header. Needs: nothing else.
final class AppDelegate: NSObject, NSApplicationDelegate {
    let brain = BrainProcess()
    let client = BrainClient()
    let tap = EventTap()
    var overlay: OverlayManager!
    var turns: TurnController!
    var menu: MenuBarController!
    var onboarding: OnboardingWindow?
    var home: HomeWindow?
    /// Setup (BrainProcess.onSetup) and model download/load progress (models.progress) for the first window.
    let startup = StartupStatus()
    private let system = SystemWatcher()
    private var permTimer: Timer?
    static let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"

    /// Create the overlay, turn controller and menu; hook up brain/client callbacks; start the
    /// brain and the event tap; show onboarding if permissions are missing.
    /// Calls: OverlayManager(), TurnController(...), MenuBarController(...), BrainProcess.start,
    ///     startTapWhenAllowed, showOnboarding. Needs: nothing else.
    func applicationDidFinishLaunching(_ notification: Notification) {
        overlay = OverlayManager()
        turns = TurnController(client: client, tap: tap, overlay: overlay)
        menu = MenuBarController(app: self)

        client.onConnected = { [weak self] in self?.sendHello() }
        client.onDisconnected = { [weak self] reason in
            NSLog("Clack: brain disconnected (\(reason))")
            self?.turns.disconnected()
            self?.overlay.buddy.view.apply(.offline)
            self?.menu.setStatus("Clack's engine is starting again...")
        }
        client.onHung = { [weak self] in self?.brain.restart(why: "it does not answer") }
        client.onMessage = { [weak self] m in self?.turns.handle(m) }
        turns.onStatus = { [weak self] state, detail in self?.menu.setStatus(detail ?? state.capitalized) }
        turns.onProgress = { [weak self] p in
            guard let self else { return }
            self.startup.accent = self.overlay.accent  // the card's "ready" arrow takes Clack's color
            self.startup.progress = p
        }
        turns.onOpenHome = { [weak self] in self?.openHome() }
        turns.onHomeURL = { [weak self] url in self?.home?.follow(url: url) }

        brain.onEndpoint = { [weak self] ep in self?.client.connect(ep) }
        brain.onFailure = { [weak self] msg in
            self?.menu.setStatus(msg)
            self?.overlay.buddy.view.apply(.error)
        }
        // The downloadable app's first launch: Python and the brain's libraries, before the brain can report.
        brain.onSetup = { [weak self] step, summary in
            guard let self else { return }
            self.startup.setup = step
            self.startup.setupSummary = summary
            if self.startup.setupError != nil {  // a retry got going again
                self.startup.setupError = nil
                self.overlay.buddy.view.apply(.loading)
            }
            self.menu.setStatus(summary)
        }
        brain.onSetupFailed = { [weak self] msg in
            guard let self else { return }
            self.startup.setupError = msg
            self.startup.setup?.state = "failed"
            self.menu.setStatus(msg)
            self.overlay.buddy.view.apply(.error)
        }
        // No question to another app may take longer than this. macOS' own limit is 6 s for each, and a limit set on an app does not hold for the
        // things inside it: one that froze in the middle of a read held Clack up for as long.
        AXUIElementSetMessagingTimeout(AXUIElementCreateSystemWide(), 1.0)
        system.onEvent = { [weak self] kind in self?.turns.systemEvent(kind) }
        system.onPermission = { [weak self] kind, on in
            guard let self else { return }
            self.sendHello()  // the brain knows what Clack may do
            if on { if kind == .inputMonitoring { self.startTapWhenAllowed() } } else {
                self.turns.showError(kind.missing)
                self.menu.setStatus(kind.missing.components(separatedBy: ":").first ?? "")
            }
        }
        system.start()

        overlay.buddy.view.apply(.loading)  // grey with the outline spinner until the models are ready
        brain.start()

        startTapWhenAllowed()
        if !Permissions.allGranted || !UserDefaults.standard.bool(forKey: "onboarded") { showOnboarding() }
    }

    /// Stop the brain process on quit, and put back what was set in other apps. Calls: BrainProcess.stop,
    /// WebAccessibility.restore. Needs: nothing.
    func applicationWillTerminate(_ notification: Notification) {
        WebAccessibility.restore()
        brain.stop()
    }

    /// Send hello (version, displays, permissions) when the socket connects.
    /// Calls: BrainClient.send(Hello), Displays.info, Permissions.info. Needs: a connected socket.
    private func sendHello() {
        client.send(Hello(shellVersion: Self.version, displays: Displays.info(), permissions: Permissions.info))
    }

    /// The event tap needs Input Monitoring; retry until granted.
    /// Calls: EventTap.start, sendHello. Needs: Input Monitoring permission.
    private func startTapWhenAllowed() {
        if tap.start() { return }
        permTimer?.invalidate()
        permTimer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] t in
            if self?.tap.start() == true {
                t.invalidate()
                self?.sendHello()
            }
        }
    }

    /// Show the onboarding window. Calls: OnboardingWindow.show. Needs: nothing.
    func showOnboarding() {
        if onboarding == nil { onboarding = OnboardingWindow(app: self) }
        onboarding?.show()
    }

    /// Open the Home window at the URL the brain sent (home.url).
    /// Calls: HomeWindow.show, MenuBarController.setStatus. Needs: TurnController.homeURL.
    func openHome() {
        guard let url = turns.homeURL else {
            turns.showError("Clack is still starting. Open Home again in a moment.")
            return
        }
        if home == nil { home = HomeWindow() }
        home?.show(url: url)
    }
}
