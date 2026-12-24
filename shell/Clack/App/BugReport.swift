// BugReport.swift: "Save a bug report..." in the menu: one zip in Downloads with what helps to find a mistake, and nothing private.
//
// In it: summary.txt (versions, Mac, permissions, displays, settings), numbers.jsonl (times and counts of the last turns), the
// end of Clack's logs, and macOS' crash reports about Clack. Everything goes through Core/Redact.swift. Nothing is sent anywhere.
//
// Calls: Redact, Permissions, NSScreen, sysctl, FileManager, /usr/bin/ditto (zip).
// Needs: nothing; it works while Clack's engine is down.
// Used by: App/MenuBarController.swift.

import AppKit
import ClackCore

enum BugReport {
    /// Write the report off the main thread; `done` gets the zip, or nil. Calls: summary, tail, ditto. Needs: the main thread.
    static func save(connected: Bool, done: @escaping (URL?) -> Void) {
        let head = summary(connected: connected)
        DispatchQueue.global(qos: .userInitiated).async {
            let zip = try? write(head)
            DispatchQueue.main.async { done(zip) }
        }
    }

    private static func clean(_ s: String) -> String { Redact.text(s, user: NSUserName(), fullName: NSFullUserName()) }

    /// Versions, the Mac, what Clack may do, and its settings. Calls: sysctlbyname, Permissions.
    private static func summary(connected: Bool) -> String {
        let info = Bundle.main.infoDictionary ?? [:], p = ProcessInfo.processInfo
        var size = 0
        sysctlbyname("hw.model", nil, &size, nil, 0)
        var model = [CChar](repeating: 0, count: max(size, 1))
        sysctlbyname("hw.model", &model, &size, nil, 0)
        let free = (try? BrainProcess.dataFolder.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey]))?.volumeAvailableCapacityForImportantUsage ?? 0
        let settings = (try? String(contentsOf: BrainProcess.dataFolder.appendingPathComponent("settings.toml"), encoding: .utf8)) ?? "(none)"
        return """
        Clack \(info["CFBundleShortVersionString"] ?? "?") (\(info["CFBundleVersion"] ?? "?")), macOS \(p.operatingSystemVersionString)
        Mac: \(String(cString: model)), \(p.physicalMemory / 1_073_741_824) GB memory, \(free / 1_000_000_000) GB free disk, awake for \(Int(p.systemUptime / 3600)) h
        Engine connected: \(connected)
        Permissions: \(Permissions.Kind.allCases.map { "\($0.rawValue) \($0.granted ? "yes" : "NO")" }.joined(separator: ", "))
        Displays: \(NSScreen.screens.map { "\(Int($0.frame.width))x\(Int($0.frame.height)) @\($0.backingScaleFactor)x" }.joined(separator: ", "))

        Settings:
        \(clean(settings))
        """
    }

    /// Collect the files in a temporary folder and zip it. Calls: tail, ditto. Needs: not the main thread.
    private static func write(_ head: String) throws -> URL {
        let fm = FileManager.default, f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH.mm.ss"
        let name = "Clack bug report \(f.string(from: Date()))"
        let dir = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString).appendingPathComponent(name)
        try fm.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: dir.deletingLastPathComponent()) }
        try head.write(to: dir.appendingPathComponent("summary.txt"), atomically: true, encoding: .utf8)
        let turns = tail(BrainProcess.dataFolder.appendingPathComponent("metrics/turns.jsonl"), bytes: 200_000).split(separator: "\n").compactMap { Redact.numbers(String($0)) }
        try turns.joined(separator: "\n").write(to: dir.appendingPathComponent("numbers.jsonl"), atomically: true, encoding: .utf8)
        for log in ["brain.log", "engine.log"] {
            try clean(tail(BrainProcess.logFolder.appendingPathComponent(log), bytes: 400_000)).write(to: dir.appendingPathComponent(log), atomically: true, encoding: .utf8)
        }
        let crashes = fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/DiagnosticReports")
        let ours = ((try? fm.contentsOfDirectory(at: crashes, includingPropertiesForKeys: [.contentModificationDateKey])) ?? []).filter { $0.lastPathComponent.hasPrefix("Clack") }
        for c in ours.sorted(by: { $0.lastPathComponent > $1.lastPathComponent }).prefix(3) {
            try clean(tail(c, bytes: 300_000)).write(to: dir.appendingPathComponent(c.lastPathComponent + ".txt"), atomically: true, encoding: .utf8)
        }
        let zip = try fm.url(for: .downloadsDirectory, in: .userDomainMask, appropriateFor: nil, create: true).appendingPathComponent(name + ".zip")
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/ditto")
        p.arguments = ["-c", "-k", "--keepParent", dir.path, zip.path]
        try p.run()
        p.waitUntilExit()
        guard p.terminationStatus == 0 else { throw CocoaError(.fileWriteUnknown) }
        return zip
    }

    /// The end of a file, from the start of a line. Calls: FileHandle.
    private static func tail(_ f: URL, bytes: UInt64) -> String {
        guard let h = try? FileHandle(forReadingFrom: f) else { return "" }
        defer { try? h.close() }
        let size = (try? h.seekToEnd()) ?? 0
        try? h.seek(toOffset: size > bytes ? size - bytes : 0)
        let s = String(decoding: (try? h.readToEnd()) ?? Data(), as: UTF8.self)
        return size > bytes ? String(s.drop { $0 != "\n" }.dropFirst()) : s
    }
}
