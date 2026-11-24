// Onboarding.swift: first-launch window for permissions, the Fn key setting and tips.
//
// Calls: SwiftUI (NSHostingView), Permissions (status, requests, System Settings links),
//     Brand (paper, dot grid, serif type, glass buttons), StartupCard (model download/load
//     progress), UserDefaults ("onboarded").
// Needs: the AppDelegate's StartupStatus.
// Used by: App/AppDelegate.swift (shown at launch when permissions are missing, and from the menu).

import AppKit
import SwiftUI

/// First-launch guided setup (BUILD.md 19.1): how far Clack is with getting its models
/// ready, permissions with deep links, the Fn key setting, then a few things to try.
final class OnboardingWindow: NSObject {
    private var window: NSWindow?
    private weak var app: AppDelegate?

    /// Calls: nothing. Needs: the AppDelegate.
    init(app: AppDelegate) { self.app = app }

    /// Create (once) and show the window. Calls: Brand.dress, NSHostingView(OnboardingView), NSApp.activate. Needs: nothing.
    func show() {
        if window == nil, let startup = app?.startup {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 600, height: 720), styleMask: [.titled, .closable],
                             backing: .buffered, defer: false)
            w.title = "Welcome to Clack"
            Brand.dress(w)
            w.isReleasedWhenClosed = false
            w.contentView = NSHostingView(rootView: OnboardingView(startup: startup, done: { [weak self] in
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

/// SwiftUI content: the getting-ready card, four permission rows (refreshed every second), Fn key
/// help, things to try. Calls: StartupCard, perm(...), step(...), Permissions.*. Needs: the
/// StartupStatus and a `done` callback.
struct OnboardingView: View {
    @ObservedObject var startup: StartupStatus
    var done: () -> Void
    @State private var tick = 0
    @State private var practice = ""
    let timer = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    /// Calls: perm(...), step(...), Permissions.open / request*. Needs: nothing.
    var body: some View {
        let _ = tick
        let granted = [Permissions.mic, Permissions.screen, Permissions.ax, Permissions.inputMonitoring].filter { $0 }.count
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                // Welcome
                if let mark = Brand.mark {
                    Image(nsImage: mark).resizable().interpolation(.high).aspectRatio(contentMode: .fit)
                        .frame(height: 46).accessibilityHidden(true)
                }
                Text("Welcome to Clack")
                    .font(Brand.serif(34, .medium)).tracking(-0.6).foregroundStyle(Brand.ink)
                    .padding(.top, 18)
                Text("Clack lives next to your cursor. Everything runs on this Mac.")
                    .font(Brand.serif(16)).foregroundStyle(Brand.muted)
                    .padding(.top, 6)

                // Models: downloading and loading in the background while you set up
                StartupCard(status: startup).padding(.top, 24)

                // 1. Permissions
                step(1, "Permissions", trailing: "\(granted) of 4 granted")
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
                Text("If a switch is on but still shows as missing, quit and reopen Clack.")
                    .font(Brand.sans(12)).foregroundStyle(Brand.muted).padding(.top, 12)

                // 2. Fn / Globe key
                step(2, "The Fn / Globe key")
                VStack(alignment: .leading, spacing: 14) {
                    Text("Dictation uses Fn+Control. In Keyboard settings, set \u{201C}Press \u{1F310} key to\u{201D} to \u{201C}Do Nothing\u{201D}.")
                        .font(Brand.serif(15)).foregroundStyle(Brand.ink2).fixedSize(horizontal: false, vertical: true)
                    Button("Open Keyboard settings") { Permissions.open(.keyboard) }
                        .buttonStyle(GlassButtonStyle(small: true))
                }
                .padding(.top, 14)

                // 3. Try it
                step(3, "Try it")
                ForEach(Array(Self.tips.enumerated()), id: \.offset) { i, tip in
                    HStack(alignment: .firstTextBaseline, spacing: 14) {
                        Text(String(format: "%02d", i + 1)).font(.system(size: 11.5, weight: .medium, design: .monospaced))
                            .foregroundStyle(Brand.muted)
                        Text(tip).font(Brand.serif(15)).foregroundStyle(Brand.ink2).fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.vertical, 11)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .overlay(alignment: .bottom) { Hairline() }
                }
                Eyebrow("Practice here").padding(.top, 22)
                TextEditor(text: $practice)
                    .font(Brand.serif(15)).foregroundStyle(Brand.ink)
                    .scrollContentBackground(.hidden)
                    .padding(.horizontal, 10).padding(.vertical, 8)
                    .frame(height: 84)
                    .background(RoundedRectangle(cornerRadius: 12).fill(Brand.paperHi.opacity(0.85)))
                    .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(Brand.ruleStrong))
                    .overlay(alignment: .topLeading) {
                        if practice.isEmpty {
                            Text("Click here, hold Fn+Control and talk.")
                                .font(Brand.serif(15)).foregroundStyle(Brand.muted)
                                .padding(.horizontal, 15).padding(.vertical, 8).allowsHitTesting(false)
                        }
                    }
                    .padding(.top, 10)
                    .accessibilityLabel("Practice box")

                // Done
                HStack(alignment: .center, spacing: 20) {
                    Text("You can close this while Clack gets ready. Its pointer is grey until then.")
                        .font(Brand.sans(12)).foregroundStyle(Brand.muted).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                    Button("Done") { done() }
                        .buttonStyle(GlassButtonStyle(prominent: true))
                        .keyboardShortcut(.defaultAction)
                }
                .padding(.top, 30)
            }
            .padding(.horizontal, 44)
            .padding(.top, 24)
            .padding(.bottom, 36)
        }
        .scrollContentBackground(.hidden)
        .background(DotPaper())
        .onReceive(timer) { _ in tick += 1 }
    }

    static let tips = [
        "Hold Control+Option and say hello out loud. Release to hear the answer.",
        "Hold Control+Option and ask \u{201C}where is the search field?\u{201D} to watch the buddy point.",
        "While holding, circle something with the mouse and ask \u{201C}what is this?\u{201D}.",
        "Click in the box below, hold Fn+Control and talk. Double-tap Fn+Control for hands-free.",
        "Double-tap Control to type a question instead.",
    ]

    /// A numbered step heading over a strong rule. Calls: Eyebrow, Hairline. Needs: nothing.
    func step(_ n: Int, _ title: String, trailing: String? = nil) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Eyebrow("Step \(n)")
            HStack(alignment: .firstTextBaseline) {
                Text(title).font(Brand.serif(21, .medium)).tracking(-0.2).foregroundStyle(Brand.ink)
                Spacer()
                if let trailing { Eyebrow(trailing) }
            }
            Hairline(strong: true).padding(.top, 8)
        }
        .padding(.top, 40)
    }

    /// One permission row with a Grant button when missing. Calls: GlassButtonStyle, Hairline. Needs: the granted flag and an action.
    @ViewBuilder
    func perm(_ name: String, _ why: String, _ granted: Bool, _ action: @escaping () -> Void) -> some View {
        let _ = tick
        HStack(alignment: .center, spacing: 14) {
            Image(systemName: granted ? "checkmark.circle.fill" : "circle")
                .font(.system(size: 17))
                .foregroundStyle(granted ? Brand.ok : Brand.muted.opacity(0.65))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 3) {
                Text(name).font(Brand.serif(15)).foregroundStyle(Brand.ink)
                Text(why).font(Brand.sans(12)).foregroundStyle(Brand.muted)
            }
            Spacer(minLength: 16)
            if granted {
                Text("Granted").font(Brand.sans(12)).foregroundStyle(Brand.muted)
            } else {
                Button("Grant\u{2026}", action: action)
                    .buttonStyle(GlassButtonStyle(small: true))
                    .accessibilityLabel("Grant \(name)")
            }
        }
        .padding(.vertical, 12)
        .overlay(alignment: .bottom) { Hairline() }
    }
}
