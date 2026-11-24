import AppKit
import SidekickCore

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

    func applicationWillTerminate(_ notification: Notification) {
        brain.stop()
    }

    private func sendHello() {
        client.send(Hello(shellVersion: Self.version, displays: Displays.info(), permissions: Permissions.info))
    }

    /// The event tap needs Input Monitoring; retry until granted.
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

    func showOnboarding() {
        if onboarding == nil { onboarding = OnboardingWindow(app: self) }
        onboarding?.show()
    }

    func openHome() {
        guard let url = turns.homeURL else {
            menu.setStatus("Home is not ready yet (brain still starting)")
            return
        }
        if home == nil { home = HomeWindow() }
        home?.show(url: url)
    }

    func setProfile(_ p: String) {
        client.send(SettingsChanged(key: "profile", value: .string(p)))
    }
}
