// SystemWatcher.swift: what happens to the Mac around Clack: sleep, another user's screen, the sound output, memory, and
// permissions that are taken away while Clack runs.
//
// None of these used to be noticed: a task went on typing into a Mac that was going to sleep, the voice stayed on headphones that were
// gone, and with a permission switched off things just stopped working.
//
// Calls: NSWorkspace notifications, CoreAudio (default output), DispatchSource (memory pressure), Permissions.
// Needs: nothing.
// Used by: App/AppDelegate.swift.

import AppKit
import ClackCore
import CoreAudio

/// Watches the Mac and reports in plain events. Calls: see the file header. Needs: the main thread.
final class SystemWatcher {
    /// A protocol kind: sleep, wake, away, back, audio_output, memory_low.
    var onEvent: ((String) -> Void)?
    /// A permission is missing now that was there before, or is back.
    var onPermission: ((Permissions.Kind, Bool) -> Void)?

    private var tokens: [NSObjectProtocol] = []
    private var memory: DispatchSourceMemoryPressure?
    private var timer: Timer?
    private var had: Set<Permissions.Kind> = []
    private var lastOutput = Date.distantPast

    /// Start watching. Calls: NSWorkspace, AudioObjectAddPropertyListenerBlock, DispatchSource.
    func start() {
        let center = NSWorkspace.shared.notificationCenter
        for (name, kind) in [(NSWorkspace.willSleepNotification, "sleep"), (NSWorkspace.didWakeNotification, "wake"),
                             (NSWorkspace.sessionDidResignActiveNotification, "away"), (NSWorkspace.sessionDidBecomeActiveNotification, "back")] {
            tokens.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in self?.onEvent?(kind) })
        }
        var at = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultOutputDevice, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        AudioObjectAddPropertyListenerBlock(AudioObjectID(kAudioObjectSystemObject), &at, .main) { [weak self] _, _ in
            guard let self, Date().timeIntervalSince(self.lastOutput) > 0.5 else { return }  // macOS says it twice
            self.lastOutput = Date()
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { self.onEvent?("audio_output") }  // the new device needs a moment
        }
        let m = DispatchSource.makeMemoryPressureSource(eventMask: [.warning, .critical], queue: .main)
        m.setEventHandler { [weak self] in self?.onEvent?("memory_low") }
        m.resume()
        memory = m
        had = Permissions.granted
        timer = Timer.scheduledTimer(withTimeInterval: 4, repeats: true) { [weak self] _ in self?.checkPermissions() }
        timer?.tolerance = 1
    }

    /// Compare with the last time. Calls: Permissions.granted.
    private func checkPermissions() {
        let now = Permissions.granted
        for k in had.subtracting(now) { onPermission?(k, false) }
        for k in now.subtracting(had) { onPermission?(k, true) }
        had = now
    }
}
