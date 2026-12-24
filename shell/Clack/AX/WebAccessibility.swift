// WebAccessibility.swift: has Chromium and Electron apps tell Accessibility what is on their pages.
//
// They leave the page out until something asks for it, because keeping it up to date costs them time. Electron listens to
// AXManualAccessibility; Chrome and the other Chromium browsers to AXEnhancedUserInterface, which is also what VoiceOver
// sets. That second one has a side effect: windows then move and resize with an animation, which upsets window managers.
// So it is only set while Clack works in the app, and put back afterwards.
//
// Calls: AXUIElementSetAttributeValue, NSRunningApplication, FileManager (which framework an app is built on).
// Needs: Accessibility permission.
// Used by: AX/AXSnapshot.swift (before every read), Capture/ScreenReader.swift (isBuilding), App/AppDelegate.swift (restore on quit).

import AppKit
import ApplicationServices
import ClackCore

/// Which apps need asking, what was set, and putting it back. Calls: see the file header.
enum WebAccessibility {
    private static let lock = NSLock()
    private nonisolated(unsafe) static var asked: [pid_t: String] = [:]  // what was set for a process, "" when nothing was needed
    private nonisolated(unsafe) static var since: [pid_t: TimeInterval] = [:]  // when
    private nonisolated(unsafe) static var used: TimeInterval = 0
    /// Chrome builds its page's elements about 2 s after being asked.
    static let buildTime: TimeInterval = 4
    /// Put back after this long without a read: a conversation goes on for a while, and asking again costs those 2 s.
    static let keepFor: TimeInterval = 120
    static let enhanced = "AXEnhancedUserInterface", manual = "AXManualAccessibility"

    /// The switch an app listens to, "" for apps that need none. Calls: FileManager. Needs: nothing.
    static func flag(for app: NSRunningApplication?) -> String {
        guard let app, let bundle = app.bundleURL else { return "" }
        if ChromiumBrowsers.contains(bundleId: app.bundleIdentifier ?? "") { return enhanced }
        let frameworks = bundle.appendingPathComponent("Contents/Frameworks")
        let has = { FileManager.default.fileExists(atPath: frameworks.appendingPathComponent($0).path) }
        if has("Electron Framework.framework") { return manual }
        return has("Chromium Embedded Framework.framework") ? enhanced : ""
    }

    /// Ask an app for its page, once per process (until restore). True if this call set something: the page is then built in
    /// the background and takes a moment to appear. Calls: flag, AXUIElementSetAttributeValue.
    @discardableResult
    static func enable(pid: pid_t) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        used = ProcessInfo.processInfo.systemUptime
        guard asked[pid] == nil else { return false }
        let name = flag(for: NSRunningApplication(processIdentifier: pid))
        asked[pid] = ""
        guard !name.isEmpty else { return false }
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.25)
        since[pid] = ProcessInfo.processInfo.systemUptime
        if AX.bool(app, name) == true { return false }  // on already (VoiceOver, another tool): not ours to turn off
        // Electron answers "unsupported" to reading the switch and still takes it, so only the result of setting it counts.
        guard AXUIElementSetAttributeValue(app, name as CFString, kCFBooleanTrue) == .success else {
            asked[pid] = nil  // it did not answer: ask again next time
            return false
        }
        asked[pid] = name
        if name == enhanced { restoreWhenUnused() }
        return true
    }

    /// A browser or Electron app Clack has only just met, whose page may still be missing, whoever asked for it (another
    /// tool may have). Calls: nothing.
    static func isBuilding(pid: pid_t) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return since[pid].map { ProcessInfo.processInfo.systemUptime - $0 < buildTime } ?? false
    }

    /// Its page was there: no more waiting for this app. Calls: nothing.
    static func built(pid: pid_t) {
        lock.lock()
        since[pid] = nil
        lock.unlock()
    }

    /// Put things back once nothing was read for keepFor. Calls: restore.
    private static func restoreWhenUnused() {
        DispatchQueue.global(qos: .utility).asyncAfter(deadline: .now() + keepFor) {
            lock.lock()
            let idle = ProcessInfo.processInfo.systemUptime - used >= keepFor - 1, any = asked.values.contains(enhanced)
            lock.unlock()
            if any { idle ? restore() : restoreWhenUnused() }
        }
    }

    /// Put back what was set, in every app. Calls: AXUIElementSetAttributeValue.
    static func restore() {
        lock.lock()
        let mine = asked
        asked = [:]
        since = [:]
        lock.unlock()
        for (pid, name) in mine where name == enhanced {  // AXManualAccessibility has no side effects, and off means a page rebuilt next time
            let app = AXUIElementCreateApplication(pid)
            AXUIElementSetMessagingTimeout(app, 0.25)
            AXUIElementSetAttributeValue(app, name as CFString, kCFBooleanFalse)
        }
    }
}
