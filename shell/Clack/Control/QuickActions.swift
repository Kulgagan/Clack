// QuickActions.swift: action.request from the brain (brain/clack_brain/actions.py), the quick actions a talk
// reply can take: open an app or website, read the calendar or the open reminders.
//
// Calls: EventKit (EKEventStore: events with repeats expanded, incomplete reminders), NSWorkspace (open apps
//     and URLs, the frontmost app), CGWindowList (wait for the app's window), InputSynth.key (Calendar's
//     view shortcuts), ScreenReader.begin / opened,
//     AppMatch (Core/AppMatch.swift).
// Needs: Calendars / Reminders full access (asked on first use; Info.plist usage strings), Accessibility
//     and Screen Recording (the on-screen read after opening an app). Nothing here changes the user's data.
// Used by: App/TurnController.swift (handle(.actionRequest)).

import AppKit
@preconcurrency import ApplicationServices
import ClackCore
import EventKit

/// Runs quick actions and answers each with an action.result. An actor, so the event store and the app list
/// are used one call at a time; calls still overlap while one waits (an app opening, the calendar read).
actor QuickActions {
    private let reader: ScreenReader
    private var store = EKEventStore()
    private var apps: [(name: String, url: URL)] = []

    /// Calls: nothing. Needs: the screen reader (what is on screen after opening something).
    init(reader: ScreenReader) { self.reader = reader }

    /// Run one request. Calls: calendar, reminders, open. Needs: nothing else.
    func perform(_ r: ActionRequest) async -> ScreenLook {
        switch r.kind {
        case "calendar": return ScreenLook(result: await calendar(r), refs: [:])
        case "reminders": return ScreenLook(result: await reminders(r), refs: [:])
        case "open": return await open(r)
        default: return ScreenLook(result: .failed(r.requestId, "unknown action \(r.kind)"), refs: [:])
        }
    }

    // MARK: - calendar and reminders (EventKit)

    /// Full access to events or reminders, asking the first time. A new store after a fresh grant: one made
    /// before it can stay empty. Calls: EKEventStore.authorizationStatus / requestFullAccessTo*. Needs: macOS 14.
    private func access(_ type: EKEntityType) async -> Bool {
        switch EKEventStore.authorizationStatus(for: type) {
        case .fullAccess:
            return true
        case .notDetermined:
            let granted: Bool
            do {
                granted = type == .event ? try await store.requestFullAccessToEvents() : try await store.requestFullAccessToReminders()
            } catch {
                return false
            }
            if granted { store = EKEventStore() }
            return granted
        default:
            return false  // denied, restricted, or write-only
        }
    }

    /// Events between start and end from every calendar, repeats expanded, in order (at most 60).
    /// Calls: access, EKEventStore.predicateForEvents / events(matching:). Needs: Calendars access.
    private func calendar(_ r: ActionRequest) async -> ActionResult {
        guard await access(.event) else { return .failed(r.requestId, "access_denied") }
        guard let s = DataItem.parseWireTime(r.start ?? ""), let e = DataItem.parseWireTime(r.end ?? ""), e > s else {
            return .failed(r.requestId, "bad range")
        }
        let events = store.events(matching: store.predicateForEvents(withStart: s, end: e, calendars: nil))
            .sorted { ($0.isAllDay ? 0 : 1, $0.startDate ?? .distantPast) < ($1.isAllDay ? 0 : 1, $1.startDate ?? .distantPast) }
        let items = events.prefix(60).map { ev in
            DataItem(title: ev.title ?? "", start: ev.startDate.map { DataItem.wireTime($0) } ?? "",
                     end: ev.endDate.map { DataItem.wireTime($0) } ?? "", allDay: ev.isAllDay,
                     source: ev.calendar?.title ?? "", location: ev.location ?? "")
        }
        return ActionResult(requestId: r.requestId, items: Array(items))
    }

    /// Open (incomplete) reminders, those with a due date first by date (at most 60). A due date without a
    /// time counts as all day. Calls: access, EKEventStore.fetchReminders. Needs: Reminders access.
    private func reminders(_ r: ActionRequest) async -> ActionResult {
        guard await access(.reminder) else { return .failed(r.requestId, "access_denied") }
        let pred = store.predicateForIncompleteReminders(withDueDateStarting: nil, ending: nil, calendars: nil)
        let items: [(Date?, DataItem)] = await withCheckedContinuation { c in
            store.fetchReminders(matching: pred) { rems in
                let cal = Calendar.current
                c.resume(returning: (rems ?? []).map { rem in
                    let comps = rem.dueDateComponents
                    let due = comps.flatMap { cal.date(from: $0) }
                    return (due, DataItem(title: rem.title ?? "", start: due.map { DataItem.wireTime($0) } ?? "",
                                          allDay: comps != nil && comps?.hour == nil, source: rem.calendar?.title ?? ""))
                })
            }
        }
        let sorted = items.sorted { a, b in
            switch (a.0, b.0) {
            case let (x?, y?): return x < y
            case (.some, nil): return true
            case (nil, .some): return false
            default: return a.1.title.localizedCaseInsensitiveCompare(b.1.title) == .orderedAscending
            }
        }
        return ActionResult(requestId: r.requestId, items: sorted.prefix(60).map { $0.1 })
    }

    // MARK: - opening an app or website

    /// Open the target, wait until it is in front with a window, switch Calendar to the asked view and day,
    /// then read the screen once it shows what was asked for (ScreenReader.opened; no image). That matters most when the app
    /// was in front already: a look right away used to return the old page.
    /// Calls: resolve, NSWorkspace.openApplication / open, waitForFront, waitForWindow, showCalendarDay, shows, ScreenReader.
    /// Needs: Accessibility and Screen Recording for the read (it comes back empty without them).
    private func open(_ r: ActionRequest) async -> ScreenLook {
        /// Calls: nothing.
        func failed(_ e: String) -> ScreenLook { ScreenLook(result: .failed(r.requestId, e), refs: [:]) }
        let target = (r.target ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard let dest = resolve(target) else { return failed("not_found") }
        let wasFront = await MainActor.run { NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0 }
        // The screen before, so that what is there already is not taken for what was asked for.
        if let display = AppWindow.display(pid: wasFront) ?? Displays.forTurn() {
            await reader.begin(r.requestId, display: display)
            await reader.ready(target: nil, at: nil, again: false)
        }
        let cfg = NSWorkspace.OpenConfiguration()
        cfg.activates = true
        let app: NSRunningApplication
        do {
            switch dest {
            case .app(let url): app = try await NSWorkspace.shared.openApplication(at: url, configuration: cfg)
            case .web(let url):
                if let name = r.withApp, !name.isEmpty, case .app(let browser)? = resolve(name) {
                    app = try await NSWorkspace.shared.open([url], withApplicationAt: browser, configuration: cfg)
                } else {
                    app = try await NSWorkspace.shared.open(url, configuration: cfg)
                }
            }
        } catch {
            return failed("open failed: \(error.localizedDescription)")
        }
        let pid = app.processIdentifier
        let alreadyThere = pid == wasFront && Self.hasWindow(pid: pid)
        if !alreadyThere {
            await waitForFront(pid: pid, timeout: 6.0)
            await waitForWindow(pid: pid, timeout: 4.0)
        }
        if app.bundleIdentifier == "com.apple.iCal", let view = r.view, !view.isEmpty {
            await showCalendarDay(pid: pid, view: view, day: r.day ?? "")
        }
        var look = r
        look.withText = true
        let want = Self.shows(dest)
        return await reader.opened(look, newWindow: !alreadyThere || want != nil) { f in
            guard f.pid == pid, !f.busy, Self.hasWindow(pid: pid) else { return false }
            return want?(f) ?? true
        }
    }

    /// How to tell that the front window shows the page that was asked for, nil for a plain app (being in front is all).
    /// A settings page has its name as the window's title (in English; in other languages any new title counts, by the
    /// signs); a website its address. Calls: AppMatch.paneName.
    private static func shows(_ dest: Target) -> (@Sendable (ScreenReader.Facts) -> Bool?)? {
        guard case .web(let url) = dest else { return nil }
        if url.scheme == "x-apple.systempreferences" {
            guard Locale.preferredLanguages.first?.hasPrefix("en") ?? true, let name = AppMatch.paneName(url) else { return { _ in nil } }
            return { LabelMatch.key($0.title).filter { $0 != " " }.contains(name) }
        }
        let host = (url.host ?? "").replacingOccurrences(of: "www.", with: "")
        return { f in f.pageAddress.isEmpty ? nil : (URL(string: f.pageAddress)?.host ?? "").contains(host) }
    }

    /// An app bundle or a website to open.
    private enum Target { case app(URL), web(URL) }

    /// What a target names: an http(s) URL, an app's bundle id, a known app name (aliases), an installed app of
    /// exactly that name, a bare domain, or the closest installed app name. Calls: AppMatch, installedApps,
    /// NSWorkspace.urlForApplication. Needs: nothing.
    private func resolve(_ target: String) -> Target? {
        guard !target.isEmpty else { return nil }
        if let pane = AppMatch.settingsURL(target) { return .web(pane) }  // straight to the setting
        let lower = target.lowercased()
        if lower.hasPrefix("http://") || lower.hasPrefix("https://") {
            return AppMatch.webURL(target).map { .web($0) }
        }
        if target.split(separator: ".").count >= 3, !target.contains(" "), !target.contains("/"),
           let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: target) {
            return .app(url)  // a bundle id: "com.apple.Safari"
        }
        if let bundle = AppMatch.aliases[AppMatch.key(target)],
           let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundle) {
            return .app(url)
        }
        for refresh in [false, true] {
            let list = installedApps(refresh: refresh)
            if let i = AppMatch.best(target, among: list.map(\.name), exactOnly: true) { return .app(list[i].url) }
            if let url = AppMatch.webURL(target) { return .web(url) }
            if let i = AppMatch.best(target, among: list.map(\.name)) { return .app(list[i].url) }
        }
        return nil
    }

    /// The .app bundles in the Applications folders (and one folder deep in /Applications), cached until a
    /// lookup misses. Calls: FileManager. Needs: nothing.
    private func installedApps(refresh: Bool) -> [(name: String, url: URL)] {
        if !apps.isEmpty && !refresh { return apps }
        let fm = FileManager.default
        let home = fm.homeDirectoryForCurrentUser.path
        let dirs = ["/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
                    home + "/Applications", "/System/Library/CoreServices/Applications"]
        var out: [(name: String, url: URL)] = []
        for d in dirs {
            for entry in (try? fm.contentsOfDirectory(atPath: d)) ?? [] {
                let url = URL(fileURLWithPath: d).appendingPathComponent(entry)
                if entry.hasSuffix(".app") {
                    out.append((String(entry.dropLast(4)), url))
                } else if d == "/Applications", !entry.hasPrefix("."), url.hasDirectoryPath {
                    for sub in (try? fm.contentsOfDirectory(atPath: url.path)) ?? [] where sub.hasSuffix(".app") {
                        out.append((String(sub.dropLast(4)), url.appendingPathComponent(sub)))
                    }
                }
            }
        }
        apps = out
        return out
    }

    /// Poll until the app is frontmost or the time is up. Calls: NSWorkspace.frontmostApplication (main actor).
    private func waitForFront(pid: pid_t, timeout: TimeInterval) async {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            if await MainActor.run(body: { NSWorkspace.shared.frontmostApplication?.processIdentifier }) == pid { return }
            try? await Task.sleep(nanoseconds: 50_000_000)
        }
    }

    /// Poll until the app has a normal window on screen or the time is up. Calls: hasWindow.
    private func waitForWindow(pid: pid_t, timeout: TimeInterval) async {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            if Self.hasWindow(pid: pid) { return }
            try? await Task.sleep(nanoseconds: 50_000_000)
        }
    }

    /// True if the process has an on-screen window at the normal level. Calls: CGWindowListCopyWindowInfo
    /// (owner and layer need no permission). Needs: nothing.
    private static func hasWindow(pid: pid_t) -> Bool {
        guard let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] else {
            return false
        }
        return list.contains { ($0[kCGWindowOwnerPID as String] as? pid_t) == pid && ($0[kCGWindowLayer as String] as? Int) == 0 }
    }

    /// Calendar's own shortcuts: Cmd+1 day view (Cmd+2 week), Cmd+T today, then Cmd+Right once per day
    /// ahead in day view (up to 14). Only while Calendar is in front, so the keys never reach another app.
    /// Calls: InputSynth.key, NSWorkspace.frontmostApplication. Needs: Accessibility (posting key events).
    private func showCalendarDay(pid: pid_t, view: String, day: String) async {
        guard await MainActor.run(body: { NSWorkspace.shared.frontmostApplication?.processIdentifier }) == pid else { return }
        let pause: UInt64 = 90_000_000
        InputSynth.key(view == "week" ? "cmd+2" : "cmd+1")
        try? await Task.sleep(nanoseconds: pause)
        InputSynth.key("cmd+t")
        try? await Task.sleep(nanoseconds: pause)
        if view == "day", let target = DataItem.parseWireTime(day) {
            let cal = Calendar.current
            let ahead = cal.dateComponents([.day], from: cal.startOfDay(for: Date()), to: cal.startOfDay(for: target)).day ?? 0
            for _ in 0..<max(0, min(ahead, 14)) {
                InputSynth.key("cmd+right")
                try? await Task.sleep(nanoseconds: 60_000_000)
            }
        }
        try? await Task.sleep(nanoseconds: 250_000_000)  // the view redraws
    }
}
