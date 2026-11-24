// ChordStateMachine.swift (SidekickCore): pure hotkey logic for the talk, dictate and typed chords.
//
// Calls: Foundation only (no event APIs, so it is unit tested).
// Needs: modifier changes, key downs and timer ticks with timestamps, fed by Hotkeys/EventTap.swift;
//     chord strings from settings (hotkeys.talk / dictate / typed via settings.update).
// Used by: Hotkeys/EventTap.swift, App/TurnController.swift (ChordEvent handling),
//     SidekickTests/CoreTests.swift.

import Foundation

/// Modifier keys the chords care about.
/// Calls: nothing. Needs: nothing.
public struct ModifierSet: OptionSet, Hashable, Sendable, CustomStringConvertible {
    public let rawValue: UInt8
    /// Calls: nothing. Needs: nothing.
    public init(rawValue: UInt8) { self.rawValue = rawValue }
    public static let control = ModifierSet(rawValue: 1 << 0)
    public static let option = ModifierSet(rawValue: 1 << 1)
    public static let command = ModifierSet(rawValue: 1 << 2)
    public static let shift = ModifierSet(rawValue: 1 << 3)
    public static let fn = ModifierSet(rawValue: 1 << 4)

    /// Parse "ctrl+option", "fn+ctrl", "ctrl+cmd+a" (non-modifier parts ignored).
    /// Calls: nothing. Needs: nothing.
    public static func parse(_ s: String) -> ModifierSet {
        var m: ModifierSet = []
        for part in s.lowercased().split(whereSeparator: { $0 == "+" || $0 == " " }) {
            switch part {
            case "ctrl", "control": m.insert(.control)
            case "opt", "option", "alt": m.insert(.option)
            case "cmd", "command": m.insert(.command)
            case "shift": m.insert(.shift)
            case "fn", "globe": m.insert(.fn)
            default: break
            }
        }
        return m
    }

    /// Chord text like "fn+ctrl" (for logs and settings). Calls: nothing. Needs: nothing.
    public var description: String {
        var p: [String] = []
        if contains(.fn) { p.append("fn") }
        if contains(.control) { p.append("ctrl") }
        if contains(.option) { p.append("option") }
        if contains(.shift) { p.append("shift") }
        if contains(.command) { p.append("cmd") }
        return p.joined(separator: "+")
    }
}

/// What the state machine reports: chord begin/end (cancelled = tap or other key), hands-free start/stop, typed box, Esc.
public enum ChordEvent: Equatable, Sendable {
    case talkBegin
    case talkEnd(cancelled: Bool)
    case dictateBegin
    case dictateEnd(cancelled: Bool)
    case handsFreeStart
    case handsFreeStop
    case typedOpen
    case escape
}

/// Chord sets and timing: 70 ms settle window, 220 ms tap limit, 350 ms double-tap window.
public struct ChordConfig: Sendable {
    public var talk: ModifierSet = [.control, .option]
    public var dictate: ModifierSet = [.fn, .control]
    public var typed: ModifierSet = [.control]  // double-tap
    public var settle: Double = 0.070
    public var tapMax: Double = 0.220
    public var doubleTapWindow: Double = 0.350
    /// Default chords: Control+Option, Fn+Control, double-tap Control. Calls: nothing. Needs: nothing.
    public init() {}
    /// Chords from setting strings (typed falls back to Control). Calls: ModifierSet.parse. Needs: nothing.
    public init(talk: String, dictate: String, typed: String) {
        self.talk = ModifierSet.parse(talk)
        self.dictate = ModifierSet.parse(dictate)
        let t = ModifierSet.parse(typed)
        self.typed = t.isEmpty ? [.control] : t
    }
}

/// Pure hotkey logic (BUILD.md 15.1). Feed modifier changes, key downs and
/// timer ticks; get chord events back. Times are seconds (monotonic).
/// Calls: nothing. Needs: callers to supply monotonic times in seconds.
public struct ChordStateMachine: Sendable {
    /// Which chord is being held.
    public enum Kind: Equatable, Sendable { case talk, dictate }
    /// Which chord was tapped (for double-tap detection).
    enum TapKind: Equatable { case talk, dictate, typed }
    /// Internal state: idle, settling (waiting out the 70 ms window), holding a chord, or waiting for every key to be released.
    enum State: Equatable {
        case idle
        case settling(start: Double, settled: Bool)
        case holding(kind: Kind, start: Double)
        case waitingRelease
    }

    public var config: ChordConfig
    public private(set) var handsFree = false
    var state: State = .idle
    var current: ModifierSet = []
    var maxSet: ModifierSet = []
    var lastTap: (kind: TapKind, time: Double)?

    /// Calls: nothing. Needs: a ChordConfig (defaults if omitted).
    public init(config: ChordConfig = ChordConfig()) { self.config = config }

    /// Every modifier that belongs to some chord. Calls: nothing. Needs: nothing.
    var relevant: ModifierSet { config.talk.union(config.dictate).union(config.typed) }

    /// When the caller should call `tick` next (end of the settle window), if any.
    public var nextDeadline: Double? {
        if case .settling(let start, let settled) = state, !settled { return start + config.settle }
        return nil
    }

    /// Which chord is currently held, if any. Calls: nothing. Needs: nothing.
    public var isHolding: Kind? {
        if case .holding(let k, _) = state { return k }
        return nil
    }

    /// Modifier state changed: start settling, recognize a chord, end a hold (tap = cancelled),
    /// or ignore unrelated combos until everything is released. Calls: registerTap, classify. Needs: nothing.
    public mutating func flagsChanged(_ m: ModifierSet, at t: Double) -> [ChordEvent] {
        current = m
        var out: [ChordEvent] = []
        switch state {
        case .idle:
            if m.isEmpty { return [] }
            if !m.isSubset(of: relevant) {
                state = .waitingRelease
                return []
            }
            maxSet = m
            state = .settling(start: t, settled: false)
        case .settling(let start, let settled):
            if m.isEmpty {
                // Released before a chord was recognised: a tap of what was held.
                if maxSet == config.typed && t - start < config.tapMax {
                    out += registerTap(.typed, at: t)
                }
                state = .idle
                return out
            }
            if !m.isSubset(of: relevant) {
                state = .waitingRelease
                return []
            }
            maxSet.formUnion(m)
            if settled || t - start >= config.settle {
                out += classify(at: t)
            }
        case .holding(let kind, let start):
            let chord = kind == .talk ? config.talk : config.dictate
            if m == chord { return [] }
            let held = t - start
            let isTap = held < config.tapMax
            out.append(kind == .talk ? .talkEnd(cancelled: isTap) : .dictateEnd(cancelled: isTap))
            if isTap { out += registerTap(kind == .talk ? .talk : .dictate, at: t) }
            state = m.isEmpty ? .idle : .waitingRelease
        case .waitingRelease:
            if m.isEmpty { state = .idle }
        }
        return out
    }

    /// Timer tick: classify once the settle window has passed. Calls: classify. Needs: nothing.
    public mutating func tick(at t: Double) -> [ChordEvent] {
        if case .settling(let start, let settled) = state, !settled, t - start >= config.settle {
            return classify(at: t)
        }
        return []
    }

    /// A non-modifier key: Esc is reported (and stops hands-free); any key cancels a hold or settle. Calls: nothing. Needs: nothing.
    public mutating func keyDown(_ keyCode: UInt16, at t: Double) -> [ChordEvent] {
        var out: [ChordEvent] = []
        let isEscape = keyCode == 53
        if isEscape {
            out.append(.escape)
            if handsFree {
                handsFree = false
                out.append(.handsFreeStop)
            }
        }
        switch state {
        case .holding(let kind, _):
            out.append(kind == .talk ? .talkEnd(cancelled: true) : .dictateEnd(cancelled: true))
            state = .waitingRelease
        case .settling:
            state = .waitingRelease  // a normal shortcut like ctrl+c
        default:
            break
        }
        lastTap = nil
        return out
    }

    /// Stop hands-free dictation from outside (silence timeout, max length).
    /// Calls: nothing. Needs: nothing.
    public mutating func stopHandsFree() { handsFree = false }

    // MARK: - private

    /// Decide which chord the settled modifiers form (or keep waiting on a prefix). Calls: nothing. Needs: nothing.
    private mutating func classify(at t: Double) -> [ChordEvent] {
        guard case .settling(let start, _) = state else { return [] }
        let m = current
        if m == config.talk {
            state = .holding(kind: .talk, start: start)
            return [.talkBegin]
        }
        if m == config.dictate {
            if handsFree {
                handsFree = false
                state = .waitingRelease
                return [.handsFreeStop]
            }
            state = .holding(kind: .dictate, start: start)
            return [.dictateBegin]
        }
        // A strict prefix of a chord (e.g. only Control so far): keep waiting.
        if m.isSubset(of: config.talk) || m.isSubset(of: config.dictate) || m == config.typed {
            state = .settling(start: start, settled: true)
            return []
        }
        state = .waitingRelease
        return []
    }

    /// Record a tap; a second tap within the window opens the typed box or starts hands-free dictation. Calls: nothing. Needs: nothing.
    private mutating func registerTap(_ kind: TapKind, at t: Double) -> [ChordEvent] {
        if let last = lastTap, last.kind == kind, t - last.time <= config.doubleTapWindow {
            lastTap = nil
            switch kind {
            case .typed: return [.typedOpen]
            case .dictate:
                handsFree = true
                return [.handsFreeStart]
            case .talk: return []
            }
        }
        lastTap = (kind, t)
        return []
    }
}
