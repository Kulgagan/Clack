// RecordingVisibility.swift: whether other apps' screen recordings and screen shares (QuickTime,
// Screenshot.app, Zoom, OBS) can see Clack's overlay windows.
//
// Calls: UserDefaults ("showInRecordings"), NSApp.windows.
// Needs: nothing.
// Used by: OverlayPanel, BuddyPanel, BubblePanel, NonActivatingPanel (their sharingType at init),
//     App/MenuBarController.swift ("Show Clack in Screen Recordings").
//
// Clack's own per-turn screenshot never sees these windows either way: ScreenCapture excludes
// Clack's whole app in its SCContentFilter, so this only changes what other recorders see.

import AppKit

/// The "Show Clack in Screen Recordings" setting. On by default.
/// Calls: UserDefaults, NSApp.windows. Needs: nothing.
enum RecordingVisibility {
    static let key = "showInRecordings"

    /// Whether other recorders see Clack. Calls: UserDefaults. Needs: nothing.
    static var shown: Bool { UserDefaults.standard.object(forKey: key) as? Bool ?? true }

    /// The sharing type every overlay panel takes. Calls: shown. Needs: nothing.
    static var sharingType: NSWindow.SharingType { shown ? .readOnly : .none }

    /// Save the setting and apply it to the open overlay panels right away.
    /// Calls: UserDefaults, NSApp.windows. Needs: nothing.
    static func set(_ on: Bool) {
        UserDefaults.standard.set(on, forKey: key)
        for w in NSApp.windows where w is OverlayPanel || w is BuddyPanel || w is BubblePanel || w is NonActivatingPanel {
            w.sharingType = sharingType
        }
    }
}
