// Onboarding.swift: first-launch window for permissions, the Fn key setting and tips.
//
// Calls: SwiftUI (NSHostingView), Permissions (status, requests, System Settings links),
//     UserDefaults ("onboarded").
// Needs: nothing else.
// Used by: App/AppDelegate.swift (shown at launch when permissions are missing, and from the menu).

import AppKit
import SwiftUI

/// First-launch guided setup (BUILD.md 19.1): permissions with deep links, the
/// Fn key setting, then a few things to try.
final class OnboardingWindow: NSObject {
    private var window: NSWindow?
    private weak var app: AppDelegate?

    /// Calls: nothing. Needs: the AppDelegate.
    init(app: AppDelegate) { self.app = app }

    /// Create (once) and show the window. Calls: NSHostingView(OnboardingView), NSApp.activate. Needs: nothing.
    func show() {
        if window == nil {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 560, height: 620), styleMask: [.titled, .closable],
                             backing: .buffered, defer: false)
            w.title = "Welcome to Sidekick"
            w.isReleasedWhenClosed = false
            w.contentView = NSHostingView(rootView: OnboardingView(done: { [weak self] in
                UserDefaults.standard.set(true, forKey: "onboarded")
                self?.window?.close()
            }))
            w.center()
            window = w
        }
        NSApp.activate(ignoringOtherApps: true)
        window?.makeKeyAndOrderFront(nil)
    }
}

/// SwiftUI content: four permission rows (refreshed every second), Fn key help, things to try.
/// Calls: Permissions.*. Needs: a `done` callback.
struct OnboardingView: View {
    var done: () -> Void
    @State private var tick = 0
    let timer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    /// Calls: perm(...), Permissions.open / request*. Needs: nothing.
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Sidekick lives next to your cursor. Everything runs on this Mac.")
                    .font(.headline)
                Text("1. Permissions").font(.title3).bold()
                perm("Microphone", "Hear you while you hold the hotkey.", Permissions.mic) {
                    Permissions.requestMic { _ in }
                    Permissions.open(.microphone)
                }
                perm("Screen Recording", "See the display under your cursor while you ask.", Permissions.screen) {
                    Permissions.requestScreen(); Permissions.open(.screen)
                }
                perm("Accessibility", "Find buttons, insert text and point precisely.", Permissions.ax) {
                    Permissions.requestAX(); Permissions.open(.accessibility)
                }
                perm("Input Monitoring", "Notice the Control+Option hotkey (listen only).", Permissions.inputMonitoring) {
                    Permissions.requestInputMonitoring(); Permissions.open(.inputMonitoring)
                }
                Text("If a switch is on but still shows as missing, quit and reopen Sidekick.")
                    .font(.caption).foregroundStyle(.secondary)

                Text("2. The Fn / Globe key").font(.title3).bold()
                HStack {
                    Text("Dictation uses Fn+Control. In Keyboard settings, set \"Press 🌐 key to\" to \"Do Nothing\".")
                    Spacer()
                    Button("Open Keyboard settings") { Permissions.open(.keyboard) }
                }

                Text("3. Try it").font(.title3).bold()
                VStack(alignment: .leading, spacing: 6) {
                    Text("• Hold Control+Option and say hello out loud. Release to hear the answer.")
                    Text("• Hold Control+Option and ask \"where is the search field?\" to watch the buddy point.")
                    Text("• While holding, circle something with the mouse and ask \"what is this?\".")
                    Text("• Click in the box below, hold Fn+Control and talk. Double-tap Fn+Control for hands-free.")
                    Text("• Double-tap Control to type a question instead.")
                }
                TextEditor(text: .constant(""))
                    .frame(height: 70)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.secondary.opacity(0.4)))
                Text("Models load in the background on first start (about 30 s). The menu bar icon shows the status.")
                    .font(.caption).foregroundStyle(.secondary)
                HStack {
                    Spacer()
                    Button("Done") { done() }.keyboardShortcut(.defaultAction)
                }
            }
            .padding(22)
        }
        .onReceive(timer) { _ in tick += 1 }
    }

    /// One permission row with a Grant button when missing. Calls: nothing. Needs: the granted flag and an action.
    @ViewBuilder
    func perm(_ name: String, _ why: String, _ granted: Bool, _ action: @escaping () -> Void) -> some View {
        let _ = tick
        HStack(alignment: .top) {
            Image(systemName: granted ? "checkmark.circle.fill" : "circle")
                .foregroundStyle(granted ? .green : .secondary)
            VStack(alignment: .leading) {
                Text(name).bold()
                Text(why).font(.caption).foregroundStyle(.secondary)
            }
            Spacer()
            if !granted { Button("Grant...", action: action) }
        }
    }
}
