// TimerCenter.swift: Clack's own timers ("set a timer for 5 minutes"). macOS gives other apps no way into the Clock app's.
//
// A timer is the moment it ends, kept in the preferences: it survives quitting Clack, a restart and sleep. One that ended meanwhile is
// told as soon as Clack is back.
//
// Calls: UserDefaults, NSSound, NSWorkspace (wake), the closure that shows the bubble.
// Needs: nothing.
// Used by: Control/DirectActions.swift (timer), App/TurnController.swift (creates it, shows the bubble).

import AppKit
import ClackCore

/// Running timers. Calls: see the file header. Needs: the main thread for its timer and sound.
@MainActor
final class TimerCenter {
    struct Entry: Codable, Equatable { var id: String; var label: String; var seconds: Double; var ends: Date }
    private var entries: [Entry] = []
    private var next: Timer?
    private var wake: NSObjectProtocol?
    private let defaults: UserDefaults
    /// Called when a timer has ended, with the sentence to show. Calls: nothing.
    var onDone: ((String) -> Void)?

    /// Take up what was running. Calls: UserDefaults, schedule.
    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        entries = (defaults.data(forKey: "timers").flatMap { try? JSONDecoder().decode([Entry].self, from: $0) } ?? []).filter { $0.ends > Date().addingTimeInterval(-86400) }
        // A Timer counts awake time only: after sleep the clock is looked at again.
        wake = NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.schedule() }
        }
        schedule()
    }

    /// Start one, or cancel by name or all of them. Calls: save, schedule.
    func run(_ a: [String: JSONValue]) throws -> DirectOutcome {
        if a["cancel"]?.boolValue ?? false {
            let label = a.text("label"), id = a.text("id")
            let gone = entries.filter { (id.isEmpty || $0.id == id) && (label.isEmpty || $0.label == label) }
            if gone.isEmpty { throw DirectError(code: "no_timer") }
            entries.removeAll { gone.contains($0) }
            save()
            return (["cancelled": .number(Double(gone.count)), "done": .bool(true)], nil)
        }
        guard let s = a.number("seconds"), s > 0, s <= 7 * 86400 else { throw DirectError(code: "failed") }
        let e = Entry(id: UUID().uuidString, label: a.text("label"), seconds: s, ends: Date().addingTimeInterval(s))
        entries.append(e)
        save()
        let kept = defaults.data(forKey: "timers").flatMap { try? JSONDecoder().decode([Entry].self, from: $0) }?.first { $0.id == e.id }
        guard let kept else { throw DirectError(code: "failed") }
        return (["seconds": .number(kept.seconds), "done": .bool(true)], DirectUndo("timer", ["cancel": .bool(true), "id": .string(e.id)]))
    }

    private func save() {
        defaults.set(try? JSONEncoder().encode(entries), forKey: "timers")
        schedule()
    }

    /// Tell those that have ended, and wait for the next. Calls: onDone, NSSound.
    private func schedule() {
        next?.invalidate()
        next = nil
        let now = Date(), done = entries.filter { $0.ends <= now }
        if !done.isEmpty {
            entries.removeAll { done.contains($0) }
            defaults.set(try? JSONEncoder().encode(entries), forKey: "timers")
            for e in done { onDone?(Self.words(e, now: now)) }
            ring(3)
        }
        guard let first = entries.map(\.ends).min() else { return }
        next = Timer.scheduledTimer(withTimeInterval: max(0.05, first.timeIntervalSinceNow), repeats: false) { [weak self] _ in MainActor.assumeIsolated { self?.schedule() } }
    }

    private func ring(_ times: Int) {
        NSSound(named: "Glass")?.play()
        if times > 1 { DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) { [weak self] in MainActor.assumeIsolated { self?.ring(times - 1) } } }
    }

    /// "Your egg timer is done.", and how long ago if Clack was not running then. Calls: nothing.
    static func words(_ e: Entry, now: Date) -> String {
        let late = now.timeIntervalSince(e.ends)
        let what = e.label.isEmpty ? "Your timer" : "Your \(e.label) timer"
        return late < 60 ? "\(what) is done." : "\(what) ended \(Int(late / 60)) minute\(Int(late / 60) == 1 ? "" : "s") ago."
    }
}
