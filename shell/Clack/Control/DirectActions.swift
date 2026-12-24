// DirectActions.swift: direct.request from the brain (brain/clack_brain/direct.py): everyday things macOS does itself, without a click.
//
// Every action has three parts: do it, read it back from where it was written (never from the variable just set), and show it on
// screen. What is sent back is what was read. Nothing is ever written over, and nothing is sent: an e-mail is only drafted.
//
// This file: the entry point, reminders, events, notes, e-mail drafts and apps. Files: DirectFiles.swift. Sound, looks,
// Wi-Fi, media, screenshots, windows and tabs: DirectMac.swift. Timers: TimerCenter.swift.
//
// Calls: EventKit, NSWorkspace, osascript (Notes has no other public way), DirectFiles, DirectMac, TimerCenter.
// Needs: Reminders / Calendars access and Automation for Notes (asked on first use), Accessibility for windows and tabs.
// Used by: App/TurnController.swift (handle(.directRequest)).

import AppKit
import ClackCore
import EventKit

/// What an action can fail with, in the protocol's words. Calls: nothing.
struct DirectError: Error {
    var code: String
    var data: [String: JSONValue] = [:]
    var choices: [String] = []
    static let notFound = DirectError(code: "not_found")
    static let notSupported = DirectError(code: "not_supported")
    /// macOS did not let Clack do it. Calls: nothing.
    static func denied(_ what: String) -> DirectError { DirectError(code: "access_denied", data: ["what": .string(what)]) }
}

/// What an action read back, and how to take it back. Calls: nothing.
typealias DirectOutcome = (data: [String: JSONValue], undo: DirectUndo?)

extension [String: JSONValue] {
    /// Typed fields of a request. Calls: nothing.
    func text(_ k: String) -> String { self[k]?.stringValue ?? "" }
    func number(_ k: String) -> Double? { if case .number(let n)? = self[k] { return n }; return nil }
}

/// Runs direct requests one at a time. Calls: see the file header.
actor DirectActions {
    private var store = EKEventStore()
    private let files = DirectFiles()
    private let timers: TimerCenter
    /// What the names in the last "which one?" stood for (paths, reminder and event ids): the answer comes back as a number.
    private var offered: [String] = []

    /// Calls: nothing. Needs: the timers (they outlive a request).
    init(timers: TimerCenter) { self.timers = timers }

    /// Do one request. Calls: run. Needs: nothing else.
    func perform(_ r: DirectRequest) async -> DirectResult {
        do {
            let (data, undo) = try await run(r)
            return DirectResult(requestId: r.requestId, ok: true, data: data, undo: undo)
        } catch let e as DirectError {
            return DirectResult(requestId: r.requestId, ok: false, error: e.code, data: e.data, choices: e.choices)
        } catch {
            // The sentence the user hears comes from the brain; the reason is for the log, without names or contents.
            let e = error as NSError
            NSLog("Clack: direct \(r.op) failed: \(e.domain) \(e.code)")
            if e.domain == NSCocoaErrorDomain, [NSFileReadNoPermissionError, NSFileWriteNoPermissionError].contains(e.code) {
                return DirectResult(requestId: r.requestId, ok: false, error: "access_denied", data: ["what": .string("Files")])
            }
            if e.domain == NSCocoaErrorDomain, e.code == NSFileWriteFileExistsError { return DirectResult(requestId: r.requestId, ok: false, error: "exists") }
            if e.domain == NSCocoaErrorDomain, e.code == NSFileWriteOutOfSpaceError {
                return DirectResult(requestId: r.requestId, ok: false, error: "full", data: ["say": .string("Your disk is full, so I couldn't do that.")])
            }
            return DirectResult(requestId: r.requestId, ok: false, error: "failed")
        }
    }

    /// The one that was picked after "which one?", nil when nothing was asked. Calls: nothing.
    private func picked(_ a: [String: JSONValue]) -> String? {
        guard let n = a.number("key"), offered.indices.contains(Int(n)) else { return nil }
        return offered[Int(n)]
    }

    /// One of several that fit equally well: ask, and remember what the names stand for. Calls: nothing.
    private func which(_ names: [String], _ ids: [String]) -> DirectError {
        offered = Array(ids.prefix(4))
        return DirectError(code: "ambiguous", choices: Array(names.prefix(4)))
    }

    /// Calls: the function for each op. Needs: typed fields as direct.parse makes them.
    private func run(_ r: DirectRequest) async throws -> DirectOutcome {
        let a = r.args, dry = r.dry ?? false
        switch r.op {
        case "reminder.add": return try await addReminder(a)
        case "reminder.done": return try await finishReminder(a, done: true)
        case "reminder.undone": return try await finishReminder(a, done: false)
        case "reminder.move": return try await moveReminder(a)
        case "reminder.remove": return try await removeItem(a, .reminder)
        case "event.add": return try await addEvent(a)
        case "event.move": return try await moveEvent(a)
        case "event.remove": return try await removeItem(a, .event)
        case "note.add": return try await addNote(a)
        case "note.remove":
            _ = try await Self.script("tell application \"Notes\" to delete note id \(Self.quoted(a.text("id")))", app: "Notes")
            return (["done": .bool(true)], nil)
        case "mail.draft": return try await draft(a)
        case "app": return try await app(a)
        case let op where op.hasPrefix("file."):
            do {
                return try await files.run(op, a, dry: dry, picked: picked(a))
            } catch let e as DirectFiles.Several {
                throw which(e.names, e.paths)
            }
        case "volume": return try DirectMac.volume(a)
        case "dark": return try await DirectMac.dark(a)
        case "wifi": return try await DirectMac.wifi(a)
        case "media": return try await DirectMac.media(a)
        case "screenshot": return try await DirectMac.screenshot(a)
        case "window": return try await DirectMac.window(a)
        case "tab": return try await DirectMac.tab(a)
        case "timer": return try await timers.run(a)
        default: throw DirectError.notSupported
        }
    }

    // MARK: - reminders and events

    /// Full access to events or reminders, asking the first time. A new store after a fresh grant: one made before it can stay
    /// empty. Calls: EKEventStore.requestFullAccessTo*.
    private func access(_ type: EKEntityType) async throws {
        let what = type == .event ? "Calendar" : "Reminders"
        switch EKEventStore.authorizationStatus(for: type) {
        case .fullAccess: return
        case .notDetermined:
            let granted = (try? await (type == .event ? store.requestFullAccessToEvents() : store.requestFullAccessToReminders())) ?? false
            guard granted else { throw DirectError.denied(what) }
            store = EKEventStore()
        default: throw DirectError.denied(what)
        }
    }

    /// "2027-03-09T18:00" or "2027-03-09" as date parts; the hour is missing for a whole day. Calls: DataItem.parseWireTime.
    private static func parts(_ iso: String) -> DateComponents? {
        guard let d = DataItem.parseWireTime(iso) else { return nil }
        return Calendar.current.dateComponents(iso.contains("T") ? [.year, .month, .day, .hour, .minute] : [.year, .month, .day], from: d)
    }

    /// Date parts as the protocol carries them, "" for none. Calls: DataItem.wireTime.
    private static func iso(_ c: DateComponents?) -> String {
        guard let c, let d = Calendar.current.date(from: c) else { return "" }
        let s = DataItem.wireTime(d)
        return c.hour == nil ? String(s.prefix(10)) : s
    }

    /// A reminder read again from a store of its own: what was really saved. Calls: EKEventStore.calendarItem.
    private func reread(_ id: String) throws -> EKReminder {
        guard let r = EKEventStore().calendarItem(withIdentifier: id) as? EKReminder else { throw DirectError(code: "failed") }
        return r
    }

    private func told(_ r: EKReminder) -> [String: JSONValue] {
        ["title": .string(r.title ?? ""), "due": .string(Self.iso(r.dueDateComponents)), "list": .string(r.calendar?.title ?? ""), "completed": .bool(r.isCompleted)]
    }

    /// Set when a reminder is due; with a time it also rings then. Calls: EKAlarm.
    private func setDue(_ r: EKReminder, _ iso: String) {
        r.dueDateComponents = iso.isEmpty ? nil : Self.parts(iso)
        for alarm in r.alarms ?? [] where alarm.structuredLocation == nil { r.removeAlarm(alarm) }  // "when I get home" stays
        if iso.contains("T"), let d = DataItem.parseWireTime(iso) { r.addAlarm(EKAlarm(absoluteDate: d)) }
    }

    private func addReminder(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        try await access(.reminder)
        guard let list = store.defaultCalendarForNewReminders() else {
            throw DirectError(code: "failed", data: ["say": .string("There is no list to put reminders in. Make one in Reminders first.")])
        }
        let r = EKReminder(eventStore: store)
        r.title = a.text("title")
        r.calendar = list
        setDue(r, a.text("due"))
        try store.save(r, commit: true)
        let saved = try reread(r.calendarItemIdentifier)
        await Self.show("com.apple.reminders")
        return (told(saved), DirectUndo("reminder.remove", ["id": .string(r.calendarItemIdentifier)]))
    }

    /// The open reminder some words mean. Calls: EKEventStore.fetchReminders, FileMatch.best.
    private func reminder(_ a: [String: JSONValue], completed: Bool = false) async throws -> EKReminder {
        try await access(.reminder)
        if let id = picked(a) ?? a["id"]?.stringValue {
            guard let r = store.calendarItem(withIdentifier: id) as? EKReminder else { throw DirectError.notFound }
            return r
        }
        let store = self.store, pred = store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: nil)
        let ids: [(String, String)] = await withCheckedContinuation { c in
            store.fetchReminders(matching: pred) { c.resume(returning: ($0 ?? []).map { ($0.calendarItemIdentifier, $0.title ?? "") }) }
        }
        let hits = FileMatch.best(ids.map(\.1), said: a.text("title"))
        guard let first = hits.first else { throw DirectError.notFound }
        if hits.count > 1 { throw which(hits.map { ids[$0].1 }, hits.map { ids[$0].0 }) }
        guard let r = store.calendarItem(withIdentifier: ids[first].0) as? EKReminder else { throw DirectError.notFound }
        return r
    }

    private func finishReminder(_ a: [String: JSONValue], done: Bool) async throws -> DirectOutcome {
        let r = try await reminder(a)
        r.isCompleted = done
        try store.save(r, commit: true)
        await Self.show("com.apple.reminders")
        return (told(try reread(r.calendarItemIdentifier)), done ? DirectUndo("reminder.undone", ["id": .string(r.calendarItemIdentifier)]) : nil)
    }

    private func moveReminder(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        let r = try await reminder(a), before = Self.iso(r.dueDateComponents), to = a.text("due")
        // Only a day was said: the hour stays, as with events. Not when undoing, which says exactly how it was.
        let keepsHour = a["id"] == nil && !to.contains("T") && before.contains("T")
        setDue(r, keepsHour ? to + before.dropFirst(10) : to)
        try store.save(r, commit: true)
        await Self.show("com.apple.reminders")
        return (told(try reread(r.calendarItemIdentifier)), DirectUndo("reminder.move", ["id": .string(r.calendarItemIdentifier), "due": .string(before)]))
    }

    /// Only for undo: remove exactly what was made. Calls: EKEventStore.remove.
    private func removeItem(_ a: [String: JSONValue], _ type: EKEntityType) async throws -> DirectOutcome {
        try await access(type)
        let id = a.text("id")
        if type == .event {
            guard let e = store.event(withIdentifier: id) else { throw DirectError.notFound }
            try store.remove(e, span: .thisEvent, commit: true)
        } else {
            guard let r = store.calendarItem(withIdentifier: id) as? EKReminder else { throw DirectError.notFound }
            try store.remove(r, commit: true)
        }
        let fresh = EKEventStore()
        return (["done": .bool(type == .event ? fresh.event(withIdentifier: id) == nil : fresh.calendarItem(withIdentifier: id) == nil)], nil)
    }

    private func told(_ e: EKEvent) -> [String: JSONValue] {
        ["title": .string(e.title ?? ""), "start": .string(e.isAllDay ? String(DataItem.wireTime(e.startDate).prefix(10)) : DataItem.wireTime(e.startDate)),
         "end": .string(DataItem.wireTime(e.endDate)), "calendar": .string(e.calendar?.title ?? "")]
    }

    private func addEvent(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        try await access(.event)
        guard let cal = store.defaultCalendarForNewEvents else {
            throw DirectError(code: "failed", data: ["say": .string("There is no calendar to put events in. Make one in Calendar first.")])
        }
        guard let start = DataItem.parseWireTime(a.text("start")) else { throw DirectError(code: "failed") }
        let e = EKEvent(eventStore: store)
        e.title = a.text("title")
        e.calendar = cal
        e.isAllDay = !a.text("start").contains("T")
        e.startDate = start
        e.endDate = DataItem.parseWireTime(a.text("end")) ?? (e.isAllDay ? start : start.addingTimeInterval(3600))
        if !e.isAllDay { e.addAlarm(EKAlarm(relativeOffset: -600)) }
        try store.save(e, span: .thisEvent, commit: true)
        guard let id = e.eventIdentifier, let saved = EKEventStore().event(withIdentifier: id) else { throw DirectError(code: "failed") }
        await Self.show("com.apple.iCal")
        return (told(saved), DirectUndo("event.remove", ["id": .string(id)]))
    }

    /// The event with this title that begins at a time. An identifier alone means the first one of a series, not the one that was moved.
    /// Calls: EKEventStore.events.
    private static func event(titled title: String, at start: Date, in store: EKEventStore) -> EKEvent? {
        store.events(matching: store.predicateForEvents(withStart: start.addingTimeInterval(-60), end: start.addingTimeInterval(60), calendars: nil))
            .first { $0.title == title && abs($0.startDate.timeIntervalSince(start)) < 61 }
    }

    /// Move the next event with this title, keeping how long it is. Calls: EKEventStore.events, FileMatch.best, event(titled:at:in:).
    private func moveEvent(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        try await access(.event)
        let day: TimeInterval = 86400
        var found: EKEvent?
        if let at = DataItem.parseWireTime(a.text("at")) {  // undo: exactly the one that was moved
            found = Self.event(titled: a.text("title"), at: at, in: store)
        } else if let id = picked(a) {
            found = store.event(withIdentifier: id)
        } else {
            let soon = store.events(matching: store.predicateForEvents(withStart: Calendar.current.startOfDay(for: Date()), end: Date().addingTimeInterval(60 * day), calendars: nil)).sorted { $0.startDate < $1.startDate }
            let hits = FileMatch.best(soon.map { $0.title ?? "" }, said: a.text("title")).map { soon[$0] }
            let titles = Set(hits.map { $0.title ?? "" })
            if titles.count > 1 { throw which(hits.map { $0.title ?? "" }, hits.compactMap(\.eventIdentifier)) }
            found = hits.first
        }
        guard let e = found, let to = DataItem.parseWireTime(a.text("start")) else { throw DirectError.notFound }
        guard e.calendar?.allowsContentModifications ?? false else {
            throw DirectError(code: "failed", data: ["say": .string("That event is on a calendar that can't be changed from here.")])
        }
        let before = told(e)["start"] ?? .string(""), long = e.endDate.timeIntervalSince(e.startDate)
        // Only a day was said: the hour stays.
        let start: Date = a.text("start").contains("T") || e.isAllDay ? to : {
            let c = Calendar.current, t = c.dateComponents([.hour, .minute], from: e.startDate)
            return c.date(bySettingHour: t.hour ?? 0, minute: t.minute ?? 0, second: 0, of: to) ?? to
        }()
        e.startDate = start
        e.endDate = start.addingTimeInterval(long)
        try store.save(e, span: .thisEvent, commit: true)
        let title = e.title ?? ""
        guard let saved = Self.event(titled: title, at: start, in: EKEventStore()) else { throw DirectError(code: "failed") }
        await Self.show("com.apple.iCal")
        return (told(saved), DirectUndo("event.move", ["title": .string(title), "at": .string(DataItem.wireTime(start)), "start": before]))
    }

    // MARK: - notes, e-mail, apps

    /// Notes can only be written through its scripting interface. The text goes in through standard input, not as an argument other
    /// processes could read. Calls: script.
    private func addNote(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        let html = a.text("text").replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;").replacingOccurrences(of: ">", with: "&gt;")
            .split(separator: "\n", omittingEmptySubsequences: false).map { "<div>\($0)</div>" }.joined()
        let id = try await Self.script("tell application \"Notes\"\nset n to make new note with properties {body:\(Self.quoted(html))}\nshow n\nactivate\nreturn id of n\nend tell", app: "Notes")
        let text = try await Self.script("tell application \"Notes\" to return plaintext of note id \(Self.quoted(id))", app: "Notes")
        return (["text": .string(text), "done": .bool(true)], DirectUndo("note.remove", ["id": .string(id)]))
    }

    /// A draft in the user's own mail app, never sent. Calls: NSWorkspace.open(mailto:).
    private func draft(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        var c = URLComponents()
        c.scheme = "mailto"
        c.path = a.text("to")
        c.queryItems = [("subject", a.text("subject")), ("body", a.text("body"))].filter { !$0.1.isEmpty }.map { URLQueryItem(name: $0.0, value: $0.1) }
        guard let url = c.url, NSWorkspace.shared.urlForApplication(toOpen: url) != nil else {
            throw DirectError(code: "failed", data: ["say": .string("There is no mail app set up on this Mac.")])
        }
        let cfg = NSWorkspace.OpenConfiguration()
        cfg.activates = true
        _ = try await NSWorkspace.shared.open(url, configuration: cfg)
        return (["done": .bool(true)], nil)
    }

    /// Switch to, quit or hide an app. Quitting is asked, never forced: an app with unsaved work says so.
    /// Calls: AppMatch, NSRunningApplication.
    private func app(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        let name = a.text("name"), what = a.text("do")
        let running = NSWorkspace.shared.runningApplications.filter { $0.activationPolicy == .regular }
        let alias = AppMatch.aliases[AppMatch.key(name)]
        let hit = running.first { $0.bundleIdentifier == alias && alias != nil } ?? AppMatch.best(name, among: running.map { $0.localizedName ?? "" }).map { running[$0] }
        if what == "open" {
            if let hit {
                hit.unhide()
                await MainActor.run { _ = hit.activate() }
                for _ in 0..<40 where !hit.isActive { try await Task.sleep(nanoseconds: 50_000_000) }
                return (["name": .string(hit.localizedName ?? name), "done": .bool(hit.isActive)], nil)
            }
            throw DirectError.notSupported  // not running: opening it is QuickActions' job
        }
        guard let hit else { throw DirectError.notFound }
        let told = hit.localizedName ?? name
        if what == "hide" {
            hit.hide()
            for _ in 0..<20 where !hit.isHidden { try await Task.sleep(nanoseconds: 50_000_000) }
            return (["name": .string(told), "done": .bool(hit.isHidden)], nil)
        }
        if hit.bundleIdentifier == "com.apple.finder" { throw DirectError(code: "failed", data: ["say": .string("The Finder is always running.")]) }
        hit.terminate()
        for _ in 0..<60 where !hit.isTerminated { try await Task.sleep(nanoseconds: 50_000_000) }
        if !hit.isTerminated { throw DirectError(code: "unsaved") }
        return (["name": .string(told), "done": .bool(true)], nil)
    }

    /// Bring an app to the front to show what was done in it, without waiting. Calls: NSWorkspace.
    static func show(_ bundle: String) async {
        guard let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundle) else { return }
        let cfg = NSWorkspace.OpenConfiguration()
        cfg.activates = true
        _ = try? await NSWorkspace.shared.openApplication(at: url, configuration: cfg)
    }

    /// A string as AppleScript writes it. Calls: nothing.
    static func quoted(_ s: String) -> String {
        "\"" + s.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"") + "\""
    }

    /// Run AppleScript in a process of its own, so a question from macOS ("Clack wants to control Notes") never blocks Clack. The
    /// script goes in through standard input. Throws access_denied when the user said no. Calls: osascript.
    static func script(_ source: String, app: String, timeout: TimeInterval = 60) async throws -> String {
        let p = Process(), input = Pipe(), out = Pipe(), err = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        p.arguments = ["-"]
        (p.standardInput, p.standardOutput, p.standardError) = (input, out, err)
        try p.run()
        try input.fileHandleForWriting.write(contentsOf: Data(source.utf8))
        try? input.fileHandleForWriting.close()
        let killer = Task { try await Task.sleep(nanoseconds: UInt64(timeout * 1e9)); p.terminate() }
        defer { killer.cancel() }
        let (o, e): (Data, Data) = await withCheckedContinuation { c in
            DispatchQueue.global().async {
                let o = out.fileHandleForReading.readDataToEndOfFile(), e = err.fileHandleForReading.readDataToEndOfFile()
                p.waitUntilExit()
                c.resume(returning: (o, e))
            }
        }
        guard p.terminationStatus == 0 else {
            let why = String(decoding: e, as: UTF8.self)
            if why.contains("-1743") || why.contains("-10004") { throw DirectError.denied(app) }
            throw DirectError(code: p.terminationReason == .uncaughtSignal ? "timeout" : "failed")
        }
        return String(decoding: o, as: UTF8.self).trimmingCharacters(in: .newlines)
    }
}
