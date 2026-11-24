import AppKit
import ApplicationServices
import AVFoundation
import CoreGraphics
import IOKit.hid
import SidekickCore

/// Permission checks and System Settings deep links (BUILD.md 19.1).
enum Permissions {
    static var mic: Bool { AVCaptureDevice.authorizationStatus(for: .audio) == .authorized }
    static var screen: Bool { CGPreflightScreenCaptureAccess() }
    static var ax: Bool { AXIsProcessTrusted() }
    static var inputMonitoring: Bool { IOHIDCheckAccess(kIOHIDRequestTypeListenEvent) == kIOHIDAccessTypeGranted }

    static var info: PermissionsInfo {
        PermissionsInfo(screen: screen, mic: mic, ax: ax, inputMonitoring: inputMonitoring)
    }

    static var allGranted: Bool { mic && screen && ax && inputMonitoring }

    static func requestMic(_ done: @escaping (Bool) -> Void) {
        AVCaptureDevice.requestAccess(for: .audio) { ok in DispatchQueue.main.async { done(ok) } }
    }

    static func requestScreen() { _ = CGRequestScreenCaptureAccess() }

    static func requestAX() {
        let opts = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(opts)
    }

    static func requestInputMonitoring() { _ = IOHIDRequestAccess(kIOHIDRequestTypeListenEvent) }

    enum Pane: String {
        case microphone = "Privacy_Microphone"
        case screen = "Privacy_ScreenCapture"
        case accessibility = "Privacy_Accessibility"
        case inputMonitoring = "Privacy_ListenEvent"
        case keyboard = "keyboard"
    }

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
