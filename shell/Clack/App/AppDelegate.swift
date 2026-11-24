// AppDelegate.swift: wires the whole shell together at launch.
//
// Calls: BrainProcess (starts the Python brain), BrainClient (WebSocket), EventTap (hotkeys),
//     OverlayManager (buddy, drawings, panels), TurnController (turn logic), MenuBarController,
//     OnboardingWindow, HomeWindow, Permissions, Displays.
// Needs: macOS permissions (Microphone, Screen Recording, Accessibility, Input Monitoring);
//     the brain at ../brain (or SIDEKICK_BRAIN_URL / SIDEKICK_BRAIN_TOKEN for a dev brain).
// Used by: App/main.swift.

import AppKit
import SidekickCore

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
    private var permTimer: Timer?
    private var helloSent = false
    static let version = "0.1.0"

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
            self?.overlay.buddy.view.apply(.offline)
            self?.menu.setStatus("Brain disconnected (\(reason)), reconnecting...")
        }
        client.onMessage = { [weak self] m in self?.turns.handle(m) }
        turns.onStatus = { [weak self] state, detail in self?.menu.setStatus(detail ?? state.capitalized) }
        turns.onHelloAck = { [weak self] a in self?.menu.setProfile(a.profile, models: a.modelsLoaded) }
        turns.onOpenHome = { [weak self] in self?.openHome() }

        brain.onEndpoint = { [weak self] ep in self?.client.connect(ep) }
        brain.onFailure = { [weak self] msg in
            self?.menu.setStatus(msg)
            self?.overlay.buddy.view.apply(.error)
        }
        overlay.buddy.view.apply(.offline)
        brain.start()

        startTapWhenAllowed()
        if !Permissions.allGranted || !UserDefaults.standard.bool(forKey: "onboarded") { showOnboarding() }
    }

    /// Stop the brain process on quit. Calls: BrainProcess.stop. Needs: nothing.
    func applicationWillTerminate(_ notification: Notification) {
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
            menu.setStatus("Home is not ready yet (brain still starting)")
            return
        }
        if home == nil { home = HomeWindow() }
        home?.show(url: url)
    }

    /// Ask the brain to switch profile (balanced / quality).
    /// Calls: BrainClient.send(SettingsChanged). Needs: nothing; the brain may refuse under memory pressure.
    func setProfile(_ p: String) {
        client.send(SettingsChanged(key: "profile", value: .string(p)))
    }
}
