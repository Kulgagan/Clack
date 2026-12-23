// EventTap.swift: global keyboard/mouse listener feeding the chord state machine.
//
// Calls: CGEvent.tapCreate (listen-only session tap), ChordStateMachine (Core/ChordStateMachine.swift).
// Needs: Input Monitoring permission.
// Used by: App/AppDelegate.swift (starts it), App/TurnController.swift (chord events, Esc,
//     physical mouse moves for drive mode); InputSynth / TextInserter mark their events with
//     syntheticMarker so they are ignored here.

import AppKit
import CoreGraphics
import ClackCore

/// Listen-only CGEventTap for flagsChanged / keyDown / mouse moves (BUILD.md 15.1, 17.4).
/// Needs Input Monitoring. Events are observed, never consumed.
final class EventTap {
    /// eventSourceUserData value marking Clack's own synthetic events. Calls: nothing. Needs: nothing.
    static let syntheticMarker: Int64 = 0x51DE

    var onChord: ((ChordEvent) -> Void)?
    var onModifiersDown: (() -> Void)?  // first chord modifier pressed (arm the mic)
    var onModifiersUp: (() -> Void)?
    var onKeyDown: ((UInt16, ModifierSet) -> Void)?
    /// Physical (non-synthetic) mouse movement, for the drive-mode kill switch.
    var onPhysicalMouseMove: ((CGPoint) -> Void)?

    private(set) var machine = ChordStateMachine()
    private var tap: CFMachPort?
    private var source: CFRunLoopSource?
    private var tickWork: DispatchWorkItem?
    private var lastMods: ModifierSet = []

    /// Apply rebound hotkeys (from settings.update). Calls: ChordConfig. Needs: chord strings like "ctrl+option".
    func configure(talk: String, dictate: String, typed: String) {
        machine.config = ChordConfig(talk: talk, dictate: dictate, typed: typed)
    }

    /// End hands-free dictation. Calls: ChordStateMachine.stopHandsFree. Needs: nothing.
    func stopHandsFree() { machine.stopHandsFree() }

    /// Install the tap on the main run loop; false if Input Monitoring is not granted. Calls: CGEvent.tapCreate, CFRunLoopAddSource. Needs: Input Monitoring.
    @discardableResult
    func start() -> Bool {
        guard tap == nil else { return true }
        let mask: CGEventMask = (1 << CGEventType.flagsChanged.rawValue) | (1 << CGEventType.keyDown.rawValue)
            | (1 << CGEventType.mouseMoved.rawValue) | (1 << CGEventType.leftMouseDragged.rawValue)
        let refcon = Unmanaged.passUnretained(self).toOpaque()
        guard let t = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .headInsertEventTap, options: .listenOnly,
                                        eventsOfInterest: mask, callback: { _, type, event, refcon in
            guard let refcon else { return Unmanaged.passUnretained(event) }
            let me = Unmanaged<EventTap>.fromOpaque(refcon).takeUnretainedValue()
            me.handle(type: type, event: event)
            return Unmanaged.passUnretained(event)
        }, userInfo: refcon) else {
            return false
        }
        tap = t
        source = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, t, 0)
        CFRunLoopAddSource(CFRunLoopGetMain(), source, .commonModes)
        CGEvent.tapEnable(tap: t, enable: true)
        return true
    }

    /// After sleep or another user's session macOS may have switched the tap off without a word: on again, or a new one if it is gone.
    /// Keys that were down then are not down now. Calls: CGEvent.tapIsEnabled / tapEnable, start.
    func revive() {
        lastMods = []
        emit(machine.flagsChanged([], at: now))
        guard let t = tap else { start(); return }
        if !CGEvent.tapIsEnabled(tap: t) { CGEvent.tapEnable(tap: t, enable: true) }
        if !CGEvent.tapIsEnabled(tap: t) {
            if let source { CFRunLoopRemoveSource(CFRunLoopGetMain(), source, .commonModes) }
            (tap, source) = (nil, nil)
            start()
        }
    }

    /// CGEventFlags -> ModifierSet. Calls: nothing. Needs: nothing.
    static func modifiers(_ flags: CGEventFlags) -> ModifierSet {
        var m: ModifierSet = []
        if flags.contains(.maskControl) { m.insert(.control) }
        if flags.contains(.maskAlternate) { m.insert(.option) }
        if flags.contains(.maskCommand) { m.insert(.command) }
        if flags.contains(.maskShift) { m.insert(.shift) }
        if flags.contains(.maskSecondaryFn) { m.insert(.fn) }
        return m
    }

    /// Seconds since boot (the state machine's clock). Calls: ProcessInfo. Needs: nothing.
    private var now: Double { ProcessInfo.processInfo.systemUptime }

    /// Handle one event: re-enable a timed-out tap, feed modifier changes and key presses to the
    /// state machine (Fn trusted only from the Fn key), report physical mouse moves.
    /// Calls: ChordStateMachine.flagsChanged / keyDown, emit, scheduleTick, callbacks. Needs: nothing.
    private func handle(type: CGEventType, event: CGEvent) {
        switch type {
        case .tapDisabledByTimeout, .tapDisabledByUserInput:
            if let tap { CGEvent.tapEnable(tap: tap, enable: true) }
        case .flagsChanged:
            var m = Self.modifiers(event.flags)
            // Fn is also set while pressing arrow/function keys; only trust it from the Fn key itself
            let keyCode = UInt16(event.getIntegerValueField(.keyboardEventKeycode))
            if keyCode != 63 && keyCode != 179 && !lastMods.contains(.fn) { m.remove(.fn) }
            if lastMods.isEmpty && !m.isEmpty { onModifiersDown?() }
            if !lastMods.isEmpty && m.isEmpty { onModifiersUp?() }
            lastMods = m
            emit(machine.flagsChanged(m, at: now))
            scheduleTick()
        case .keyDown:
            let code = UInt16(event.getIntegerValueField(.keyboardEventKeycode))
            let synthetic = event.getIntegerValueField(.eventSourceUserData) == Self.syntheticMarker
            if !synthetic {
                emit(machine.keyDown(code, at: now))
                onKeyDown?(code, Self.modifiers(event.flags))
            }
        case .mouseMoved, .leftMouseDragged:
            if event.getIntegerValueField(.eventSourceUserData) != Self.syntheticMarker {
                onPhysicalMouseMove?(event.location)
            }
        default:
            break
        }
    }

    /// Wake up at the state machine's next deadline (tap / hold timing). Calls: ChordStateMachine.tick, emit. Needs: nothing.
    private func scheduleTick() {
        tickWork?.cancel()
        guard let deadline = machine.nextDeadline else { return }
        let delay = max(0, deadline - now) + 0.002
        let w = DispatchWorkItem { [weak self] in
            guard let self else { return }
            self.emit(self.machine.tick(at: self.now))
        }
        tickWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: w)
    }

    /// Forward chord events. Calls: onChord. Needs: nothing.
    private func emit(_ events: [ChordEvent]) {
        for e in events { onChord?(e) }
    }
}
