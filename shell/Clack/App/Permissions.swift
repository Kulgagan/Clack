// Permissions.swift: checks and requests the four macOS permissions Sidekick needs.
//
// Calls: AVCaptureDevice (Microphone), CGPreflight/RequestScreenCaptureAccess (Screen Recording),
//     AXIsProcessTrusted(WithOptions) (Accessibility), IOHIDCheckAccess/RequestAccess
//     (Input Monitoring), NSWorkspace.open (System Settings deep links).
// Needs: macOS 14.2+; the app's entitlements and Info.plist usage strings.
// Used by: App/AppDelegate.swift (hello message, menu), App/Onboarding.swift (status and
//     buttons), App/TurnController.swift (refuse turns without permissions).

import AppKit
import ApplicationServices
import AVFoundation
import CoreGraphics
import IOKit.hid
import SidekickCore

/// Permission checks and System Settings deep links (BUILD.md 19.1).
/// Calls: system permission APIs listed above. Needs: nothing.
enum Permissions {
    /// Microphone authorized. Calls: AVCaptureDevice.authorizationStatus. Needs: nothing.
    static var mic: Bool { AVCaptureDevice.authorizationStatus(for: .audio) == .authorized }
    /// Screen Recording granted. Calls: CGPreflightScreenCaptureAccess. Needs: nothing.
    static var screen: Bool { CGPreflightScreenCaptureAccess() }
    /// Accessibility trusted. Calls: AXIsProcessTrusted. Needs: nothing.
    static var ax: Bool { AXIsProcessTrusted() }
    /// Input Monitoring granted. Calls: IOHIDCheckAccess. Needs: nothing.
    static var inputMonitoring: Bool { IOHIDCheckAccess(kIOHIDRequestTypeListenEvent) == kIOHIDAccessTypeGranted }

    /// All four flags as the protocol's PermissionsInfo (sent in hello).
    /// Calls: the properties above. Needs: Core/Messages.swift.
    static var info: PermissionsInfo {
        PermissionsInfo(screen: screen, mic: mic, ax: ax, inputMonitoring: inputMonitoring)
    }

    /// True when all four are granted. Calls: the properties above. Needs: nothing.
    static var allGranted: Bool { mic && screen && ax && inputMonitoring }

    /// Ask for the microphone; calls back on the main queue. Calls: AVCaptureDevice.requestAccess. Needs: nothing.
    static func requestMic(_ done: @escaping (Bool) -> Void) {
        AVCaptureDevice.requestAccess(for: .audio) { ok in DispatchQueue.main.async { done(ok) } }
    }

    /// Ask for Screen Recording. Calls: CGRequestScreenCaptureAccess. Needs: nothing.
    static func requestScreen() { _ = CGRequestScreenCaptureAccess() }

    /// Show the Accessibility prompt. Calls: AXIsProcessTrustedWithOptions. Needs: nothing.
    static func requestAX() {
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(opts)
    }

    /// Ask for Input Monitoring. Calls: IOHIDRequestAccess. Needs: nothing.
    static func requestInputMonitoring() { _ = IOHIDRequestAccess(kIOHIDRequestTypeListenEvent) }

    /// System Settings panes Sidekick links to. Calls: nothing. Needs: nothing.
    enum Pane: String {
        case microphone = "Privacy_Microphone"
        case screen = "Privacy_ScreenCapture"
        case accessibility = "Privacy_Accessibility"
        case inputMonitoring = "Privacy_ListenEvent"
        case keyboard = "keyboard"
    }

    /// Open a System Settings pane. Calls: NSWorkspace.open. Needs: nothing.
    static func open(_ pane: Pane) {
        let s: String
        if pane == .keyboard {
            s = "x-apple.systempreferences:com.apple.Keyboard-Settings.extension"
        } else {
            s = "x-apple.systempreferences:com.apple.preference.security?\(pane.rawValue)"
        }
        if let url = URL(string: s) { NSWorkspace.shared.open(url) }
    }
}
