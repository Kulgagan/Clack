// AXWatcher.swift: listens to what an app tells Accessibility after an action: a value changed, a window opened, a menu came up.
//
// Calls: AXObserverCreate / AXObserverAddNotification (callbacks on the main run loop).
// Needs: Accessibility permission.
// Used by: Capture/ScreenReader.swift (one of the ways it notices that an action did something).

import ApplicationServices
import Foundation
import os

/// Watches one app at a time. What an app reports before the action is remembered per element, so a clock or a progress bar
/// that reports all the time does not count as a reaction. Calls: see the file header.
final class AXWatcher: @unchecked Sendable {
    /// Notification -> the kind of sign it is (Core/Reaction.swift). Calls: nothing.
    /// (The focused element is asked for instead: ScreenReader has to know where it went.)
    private static let kinds: [String: String] = [
        kAXFocusedWindowChangedNotification: "window", kAXMainWindowChangedNotification: "window",
        kAXWindowCreatedNotification: "window", kAXSheetCreatedNotification: "window", kAXDrawerCreatedNotification: "window",
        kAXMenuOpenedNotification: "menu", kAXMenuClosedNotification: "menu", kAXValueChangedNotification: "value", kAXTitleChangedNotification: "value",
        kAXSelectedChildrenChangedNotification: "value", kAXSelectedRowsChangedNotification: "value", kAXSelectedCellsChangedNotification: "value",
        kAXRowCountChangedNotification: "layout", kAXRowExpandedNotification: "layout", kAXRowCollapsedNotification: "layout",
        kAXLayoutChangedNotification: "layout", "AXLoadComplete": "layout", "AXLayoutComplete": "layout", "AXExpandedChanged": "layout",
    ]
    private struct State { var noise = Set<String>(); var signs = [String](); var armed = false; var target: CFHashCode?; var targetSpoke = false }
    private let state = OSAllocatedUnfairLock(initialState: State())
    private var observer: AXObserver?
    private var pid: pid_t = 0

    /// Watch this app from now on; everything it reports until arm() is what it does by itself. Calls: AXObserver*.
    /// Needs: the main thread (its run loop gets the callbacks).
    @MainActor func watch(_ p: pid_t) {
        state.withLock { $0 = State(noise: p == pid ? $0.noise : [], signs: [], armed: false) }
        guard p != pid || observer == nil else { return }
        stop()
        pid = p
        var made: AXObserver?
        guard p > 0, AXObserverCreate(p, { _, el, name, me in
            guard let me else { return }
            Unmanaged<AXWatcher>.fromOpaque(me).takeUnretainedValue().heard(name as String, el)
        }, &made) == .success, let made else { return }
        let app = AXUIElementCreateApplication(p)
        AXUIElementSetMessagingTimeout(app, 0.1)
        let me = Unmanaged.passUnretained(self).toOpaque()
        for name in Self.kinds.keys where AXObserverAddNotification(made, app, name as CFString, me) == .cannotComplete { break }  // too busy to listen
        CFRunLoopAddSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(made), .commonModes)
        observer = made
    }

    /// Stop listening. Calls: CFRunLoopRemoveSource.
    @MainActor func stop() {
        if let o = observer { CFRunLoopRemoveSource(CFRunLoopGetMain(), AXObserverGetRunLoopSource(o), .commonModes) }
        observer = nil
        pid = 0
    }

    /// The action happens now: what is new from here on is a reaction, except from the target itself. Calls: nothing.
    func arm(target: AXUIElement?) {
        let t = target.map { CFHash($0) }
        state.withLock { $0.signs = []; $0.armed = true; $0.target = t; $0.targetSpoke = false }
    }

    /// Did the target itself report something? Calls: nothing.
    var targetSpoke: Bool { state.withLock { $0.targetSpoke } }

    /// The kinds of sign heard since arm(), each once. Calls: nothing.
    var signs: [String] { state.withLock { $0.signs } }

    /// One notification. Calls: nothing.
    private func heard(_ name: String, _ el: AXUIElement) {
        guard let kind = Self.kinds[name] else { return }
        let from = CFHash(el), key = "\(name) \(from)"
        state.withLock {
            if !$0.armed { $0.noise.insert(key) } else if from == $0.target { $0.targetSpoke = true } else if !$0.noise.contains(key), !$0.signs.contains(kind) { $0.signs.append(kind) }
        }
    }
}
