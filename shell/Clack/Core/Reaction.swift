// Reaction.swift (ClackCore): did that click do anything? When to stop waiting after an action, and what to say about it.
//
// Until 2026-12-22 a look waited until two captures in a row matched. They always match before the app has reacted, so
// Clack read the old screen, was told "nothing changed", and turned a switch it had just turned off back on. Now every
// action has a baseline, and the wait is for a difference from it, and only then for quiet.
//
// Calls: nothing (pure, unit tested).
// Needs: samples taken by Capture/ScreenReader.swift (pictures) and AX/AXWatcher.swift (what Accessibility reports).
// Used by: Capture/ScreenReader.swift. bench/reaction.py is the same in Python for the simulated Macs: both play
//     protocol/traces/reaction.json (ClackTests/ReactionTests.swift, brain/tests/test_lag.py).

import Foundation

/// How an action went, in the protocol's words (ActionResult.outcome). Calls: nothing.
public enum ReactionOutcome: String, Codable, Sendable {
    case confirmed  // the expected effect is there
    case changed    // something reacted and came to rest; not the expected effect, if one was named
    case loading    // still loading after the full wait
    case nothing    // no reaction in the full wait
}

/// How long to wait, in milliseconds since the wait began. Calls: nothing.
public struct ReactionLimits: Sendable {
    /// Nothing at all in this time: nothing happened.
    public var react: Double = 2200
    /// No change for this long: it has settled.
    public var quiet: Double = 100
    /// The same after another page or window came up: those fill in piece by piece.
    public var pageQuiet: Double = 350
    /// The expected effect has to come to rest too (a page), not only be there (a switch).
    public var rest = false
    /// It reacted, but not as expected: this much longer for the expected effect.
    public var grace: Double = 600
    /// Still loading after this: say so.
    public var load: Double = 8000
    /// It reacted and never came to rest (counted from when it stopped loading).
    public var most: Double = 3500
    /// Calls: nothing.
    public init() {}
}

/// What Accessibility says in a few quick questions (1 to 3 ms when the app is not busy). Calls: nothing.
public struct ScreenFacts: Equatable, Sendable {
    public var pid: Int32
    public var title = ""
    public var focus: [Double] = []     // the focused element's frame, global
    public var focusValue = ""
    public var pageAddress = ""
    public var loading = false
    public var busy = false             // the app did not answer everything: what is missing is unknown, not empty
    /// Calls: nothing.
    public init(pid: Int32 = 0) { self.pid = pid }

    /// What is another than before the action: "app", "title", "focus". What one of the two could not read is no difference. Calls: nothing.
    public func differs(from b: ScreenFacts) -> [String] {
        let known = !busy && !b.busy
        return [("app", pid != b.pid), ("title", known && title != b.title), ("focus", known && focus != b.focus)].filter(\.1).map(\.0)
    }

    /// Is another page or window there? nil: there is no telling. Calls: nothing.
    public func anotherPage(than b: ScreenFacts) -> Bool? {
        if b.busy { return nil }
        return !busy && (title != b.title || (pageAddress != b.pageAddress && !pageAddress.isEmpty))
    }

    /// Did a switch change, from its value before and now? nil: there is no telling, because one of them could not be read or is empty (a
    /// switch always has a state). An empty one was once a change, and a switch was confirmed 1 ms after the click on a page that takes a
    /// second. Calls: nothing.
    public static func toggled(from was: String?, to now: String?) -> Bool? {
        guard let was, let now, !was.isEmpty, !now.isEmpty else { return nil }
        return was != now
    }
}

/// The screen at one moment, compared with just before the action. Calls: nothing.
public struct ReactionSample: Sendable {
    /// ms since the wait began (right after the action; for a second look at the same one, since then).
    public var t: Double
    /// Tiles that differ from before the action, away from the target, without what always moves.
    public var tiles = 0
    /// The target itself looks different or took the keyboard: it felt the click, which is no effect yet. (A button in Chrome
    /// takes the keyboard at once; the page followed 0.6 s later, and by then it had been pressed again.)
    public var near = false
    /// Tiles that differ from the sample before, without what always moves.
    public var moving = 0
    /// What Accessibility reported since the action: value, focus, title, window, menu, layout, app.
    public var signs: [String] = []
    /// The page says it is still loading.
    public var loading = false
    /// The expected effect is there; nil: none is known for this action.
    public var met: Bool?
    /// Calls: nothing.
    public init(t: Double, tiles: Int = 0, near: Bool = false, moving: Int = 0, signs: [String] = [], loading: Bool = false, met: Bool? = nil) {
        self.t = t; self.tiles = tiles; self.near = near; self.moving = moving; self.signs = signs; self.loading = loading; self.met = met
    }
}

/// Takes samples until it can say how the action went. Calls: nothing.
public struct ReactionJudge: Sendable {
    /// Signs that another page or window came up.
    static let page: Set<String> = ["title", "window", "app"]
    public var limits: ReactionLimits
    private var first: Double?      // when something away from the target first differed
    private var lastMove = 0.0
    private var told = 0            // signs seen so far
    private var loaded = 0.0        // when it last said it was loading

    /// Calls: nothing.
    public init(_ limits: ReactionLimits = ReactionLimits()) { self.limits = limits }

    /// nil: keep waiting. The order matters: what is confirmed is never waited for. Calls: nothing.
    public mutating func add(_ s: ReactionSample) -> ReactionOutcome? {
        let met = s.met ?? false
        if met, !s.loading, !limits.rest { return .confirmed }
        if s.moving > 0 || s.signs.count > told || s.loading { lastMove = s.t }
        told = s.signs.count
        if first == nil, s.tiles > 0 || !s.signs.isEmpty { first = s.t }
        if s.loading {
            loaded = s.t
            return s.t >= limits.load ? .loading : nil
        }
        let slow = !Self.page.isDisjoint(with: s.signs) || (met && limits.rest)
        let quiet = s.t - lastMove >= (slow ? limits.pageQuiet : limits.quiet)
        if met, quiet { return .confirmed }
        if let first {
            if quiet, s.met == nil || s.t >= first + limits.grace { return .changed }
            return s.t - loaded >= limits.most ? (met ? .confirmed : .changed) : nil
        }
        return s.t >= limits.react ? (s.near ? .changed : .nothing) : nil
    }
}

/// Tiles that move by themselves: a video, a spinner, a clock, a blinking caret. Not a reaction, and nothing to wait for.
/// A tile is one once it has differed between samples for `long` ms without a rest of `rest` ms, or when it moved before
/// the action was even done. Calls: nothing.
public struct RestlessTiles: Sendable {
    public var long: Double = 700
    public var rest: Double = 250
    private var since: [Int: Double] = [:]  // tile -> when this run of changes began
    private var last: [Int: Double] = [:]
    public private(set) var known: Set<Int> = []

    /// Calls: nothing.
    public init() {}

    /// Tiles that differed between two looks before the action. Calls: nothing.
    public mutating func before(_ changed: Set<Int>) { known.formUnion(changed) }

    /// Tiles that differ from the last sample; returns those that count as movement. Calls: nothing.
    public mutating func seen(_ changed: Set<Int>, at t: Double) -> Set<Int> {
        for k in changed {
            if let l = last[k], t - l <= rest {} else { since[k] = t }
            last[k] = t
            if t - (since[k] ?? t) >= long { known.insert(k) }
        }
        return changed.subtracting(known)
    }
}
