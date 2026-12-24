// DirectFiles.swift: finding, opening, renaming, moving, copying and throwing away files, and new folders.
//
// Which file is meant is worked out from the words (Core/FileMatch.swift): the Finder's folder and the usual folders first, then
// Spotlight. Two that fit equally well are a question. Nothing is written over; throwing away means the Trash.
//
// Calls: FileManager, MDQuery (Spotlight), NSWorkspace (reveal, open), DirectActions.script (what is selected in the Finder).
// Needs: access to the user's folders (macOS asks on first use), Automation for the Finder only for "this file" and "here".
// Used by: Control/DirectActions.swift.

import AppKit
import ClackCore
import UniformTypeIdentifiers

/// The file actions. Calls: see the file header.
struct DirectFiles: Sendable {
    /// Several files fit the words. Calls: nothing.
    struct Several: Error { var names: [String]; var paths: [String] }

    private var fm: FileManager { FileManager.default }

    /// Calls: the function for each op. picked: the path chosen after "which one?".
    func run(_ op: String, _ a: [String: JSONValue], dry: Bool, picked: String?) async throws -> DirectOutcome {
        switch op {
        case "file.folder": return try await newFolder(a)
        case "file.back": return try back(a)
        case "file.open" where a.text("what") == "latest": return try await open(latest(a))
        default: break
        }
        if op == "file.find" { return try await find(a, picked: picked) }
        let url: URL
        if let p = picked ?? a["path"]?.stringValue { url = URL(fileURLWithPath: p) } else { url = try await one(a) }
        guard fm.fileExists(atPath: url.path) else { throw DirectError.notFound }
        if dry { return (["name": .string(url.lastPathComponent), "path": .string(url.path)], nil) }
        switch op {
        case "file.open": return try await open(url)
        case "file.rename":
            let to = url.deletingLastPathComponent().appendingPathComponent(FileMatch.renamed(url.lastPathComponent, to: a.text("to"), isFolder: isFolder(url)))
            return try await move(url, to: to)
        case "file.move":
            let folder = try await self.folder(a.text("to"), near: url)
            return try await move(url, to: folder.appendingPathComponent(url.lastPathComponent))
        case "file.copy":
            let folder = a.text("to").isEmpty ? url.deletingLastPathComponent() : try await self.folder(a.text("to"), near: url)
            var to = folder.appendingPathComponent(url.lastPathComponent)
            if fm.fileExists(atPath: to.path) { to = folder.appendingPathComponent(FileMatch.copyName(of: url.lastPathComponent) { fm.fileExists(atPath: folder.appendingPathComponent($0).path) }) }
            try fm.copyItem(at: url, to: to)
            await reveal(to)
            return (told(to), DirectUndo("file.back", ["from": .string(to.path), "trash": .bool(true)]))
        case "file.trash":
            var there: NSURL?
            try fm.trashItem(at: url, resultingItemURL: &there)
            guard !fm.fileExists(atPath: url.path), let t = there as URL? else { throw DirectError(code: "failed") }
            return (["name": .string(url.lastPathComponent), "exists": .bool(fm.fileExists(atPath: t.path))], DirectUndo("file.back", ["from": .string(t.path), "to": .string(url.path)]))
        default: throw DirectError.notSupported
        }
    }

    // MARK: - doing

    /// Name and folder of a file as it is on the disk now. Calls: FileManager.
    private func told(_ url: URL) -> [String: JSONValue] {
        ["name": .string(url.lastPathComponent), "folder": .string(fm.displayName(atPath: url.deletingLastPathComponent().path)), "path": .string(url.path), "exists": .bool(fm.fileExists(atPath: url.path)), "done": .bool(fm.fileExists(atPath: url.path))]
    }

    /// Move or rename, never over something else. Renaming only the case of a name ("a.txt" to "A.txt") is not a clash.
    /// Calls: FileManager.moveItem.
    private func move(_ url: URL, to: URL) async throws -> DirectOutcome {
        if fm.fileExists(atPath: to.path), to.path.lowercased() != url.path.lowercased() || to.path == url.path {
            throw DirectError(code: "exists", data: ["name": .string(to.lastPathComponent)])
        }
        try fm.moveItem(at: url, to: to)
        await reveal(to)
        return (told(to), DirectUndo("file.back", ["from": .string(to.path), "to": .string(url.path)]))
    }

    /// Undo: put a file back where it was, or throw a copy or a new folder away again. Calls: FileManager.
    private func back(_ a: [String: JSONValue]) throws -> DirectOutcome {
        let from = URL(fileURLWithPath: a.text("from"))
        guard fm.fileExists(atPath: from.path) else { throw DirectError.notFound }
        if a["trash"]?.boolValue ?? false {
            // A folder that has been used since is not ours to throw away.
            if isFolder(from), a["empty"]?.boolValue ?? false, !((try? fm.contentsOfDirectory(atPath: from.path)) ?? []).filter({ $0 != ".DS_Store" }).isEmpty { throw DirectError(code: "failed") }
            try fm.trashItem(at: from, resultingItemURL: nil)
        } else {
            let to = URL(fileURLWithPath: a.text("to"))
            guard !fm.fileExists(atPath: to.path) || to.path.lowercased() == from.path.lowercased() else { throw DirectError(code: "exists", data: ["name": .string(to.lastPathComponent)]) }
            try fm.moveItem(at: from, to: to)
        }
        return (["done": .bool(!fm.fileExists(atPath: from.path) || a.text("to").lowercased() == from.path.lowercased())], nil)
    }

    private func newFolder(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        let place = a.text("folder").isEmpty ? await here() ?? standard("Desktop") : try await folder(a.text("folder"), near: nil)
        let url = place.appendingPathComponent(FileMatch.renamed("", to: a.text("name"), isFolder: true))
        if fm.fileExists(atPath: url.path) { throw DirectError(code: "exists", data: ["name": .string(url.lastPathComponent)]) }
        try fm.createDirectory(at: url, withIntermediateDirectories: false)
        await reveal(url)
        return (told(url), DirectUndo("file.back", ["from": .string(url.path), "trash": .bool(true), "empty": .bool(true)]))
    }

    private func open(_ url: URL) async throws -> DirectOutcome {
        let cfg = NSWorkspace.OpenConfiguration()
        cfg.activates = true
        _ = try await NSWorkspace.shared.open(url, configuration: cfg)
        return (told(url), nil)
    }

    private func find(_ a: [String: JSONValue], picked: String?) async throws -> DirectOutcome {
        let hits = picked.map { [URL(fileURLWithPath: $0)] } ?? candidates(a)
        guard let first = hits.first else { throw DirectError.notFound }
        await reveal(first)
        var d = told(first)
        d["count"] = .number(Double(hits.count))
        return (d, nil)
    }

    /// Show a file in the Finder. Calls: NSWorkspace.
    private func reveal(_ url: URL) async { await MainActor.run { NSWorkspace.shared.activateFileViewerSelecting([url]) } }

    // MARK: - which one?

    private func isFolder(_ url: URL) -> Bool { (try? url.resourceValues(forKeys: [.isDirectoryKey, .isPackageKey])).map { ($0.isDirectory ?? false) && !($0.isPackage ?? false) } ?? false }

    /// The user's own folders by name. Calls: FileManager.
    private func standard(_ name: String) -> URL {
        let home = fm.homeDirectoryForCurrentUser
        return name == "Home" ? home : home.appendingPathComponent(name)
    }

    /// The folder the front Finder window shows, nil without one. Calls: DirectActions.script.
    private func here() async -> URL? {
        guard await MainActor.run(body: { NSWorkspace.shared.frontmostApplication?.bundleIdentifier }) == "com.apple.finder" else { return nil }
        guard let p = try? await DirectActions.script("tell application \"Finder\" to return POSIX path of (insertion location as alias)", app: "Finder"), !p.isEmpty else { return nil }
        return URL(fileURLWithPath: p)
    }

    /// Exactly one file or folder for some words, or a question. Calls: candidates, DirectActions.script.
    private func one(_ a: [String: JSONValue]) async throws -> URL {
        if a.text("what") == "this" {
            let s = try await DirectActions.script("tell application \"Finder\"\nset out to \"\"\nrepeat with f in (get selection as alias list)\nset out to out & POSIX path of f & linefeed\nend repeat\nreturn out\nend tell", app: "Finder")
            let paths = s.split(separator: "\n").map(String.init)
            guard let p = paths.first else { throw DirectError.notFound }
            if paths.count > 1 { throw Several(names: paths.map { URL(fileURLWithPath: $0).lastPathComponent }, paths: paths) }
            return URL(fileURLWithPath: p)
        }
        let hits = candidates(a, here: await here())
        guard let first = hits.first else { throw DirectError.notFound }
        if hits.count == 1 { return first }
        // The same name in several places is told apart by the folder.
        let same = Set(hits.map(\.lastPathComponent)).count < hits.count
        throw Several(names: hits.map { same ? "\($0.lastPathComponent) in \(fm.displayName(atPath: $0.deletingLastPathComponent().path))" : $0.lastPathComponent }, paths: hits.map(\.path))
    }

    /// Everything that fits the words equally well: what lies in the Finder's folder wins over the usual folders, those over the rest of
    /// the home folder. Calls: FileMatch.best, spotlight.
    private func candidates(_ a: [String: JSONValue], here: URL? = nil) -> [URL] {
        let said = a.text("what"), kind = a.text("kind")
        let places = a.text("folder").isEmpty ? [here, standard("Desktop"), standard("Documents"), standard("Downloads")].compactMap { $0 } : [standard(a.text("folder"))]
        var found: [URL] = []
        for (n, group) in [Array(places.prefix(here == nil ? 0 : 1)), places].enumerated() {
            found = group.flatMap { contents($0) }.filter { matches($0, kind: kind) }
            let hits = FileMatch.best(found.map(\.lastPathComponent), said: said).map { found[$0] }
            if !hits.isEmpty, n == 0 || FileMatch.score(hits[0].lastPathComponent, said: said) >= 3 { return unique(hits) }
        }
        let wider = spotlight(said, in: a.text("folder").isEmpty ? standard("Home") : places[0]).filter { matches($0, kind: kind) }
        let all = unique(found + wider)
        return FileMatch.best(all.map(\.lastPathComponent), said: said).map { all[$0] }
    }

    private func unique(_ urls: [URL]) -> [URL] {
        var seen = Set<String>()
        return urls.filter { seen.insert($0.standardizedFileURL.path).inserted }
    }

    /// Visible things in a folder. Calls: FileManager.
    private func contents(_ d: URL) -> [URL] {
        (try? fm.contentsOfDirectory(at: d, includingPropertiesForKeys: [.isDirectoryKey, .addedToDirectoryDateKey, .contentModificationDateKey, .contentTypeKey], options: [.skipsHiddenFiles])) ?? []
    }

    /// Is a file of the kind that was said? Calls: UTType.
    private func matches(_ url: URL, kind: String) -> Bool {
        if kind.isEmpty { return true }
        if kind == "folder" { return isFolder(url) }
        guard let t = (try? url.resourceValues(forKeys: [.contentTypeKey]))?.contentType else { return false }
        switch kind {
        case "pdf": return t.conforms(to: .pdf)
        case "screenshot": return t.conforms(to: .image) && url.lastPathComponent.range(of: "screen ?shot", options: [.regularExpression, .caseInsensitive]) != nil
        case "image": return t.conforms(to: .image)
        case "movie": return t.conforms(to: .movie)
        case "spreadsheet": return t.conforms(to: .spreadsheet) || t.conforms(to: .commaSeparatedText)
        case "presentation": return t.conforms(to: .presentation)
        case "archive": return t.conforms(to: .archive)
        default: return t.conforms(to: .content) && !t.conforms(to: .image) && !t.conforms(to: .movie)
        }
    }

    /// The newest file of a kind in a folder, by when it came there. Calls: contents.
    private func latest(_ a: [String: JSONValue]) throws -> URL {
        let places = a.text("folder").isEmpty ? ["Desktop", "Downloads", "Documents"].map(standard) : [standard(a.text("folder"))]
        func came(_ u: URL) -> Date {
            let v = try? u.resourceValues(forKeys: [.addedToDirectoryDateKey, .contentModificationDateKey])
            return v?.addedToDirectoryDate ?? v?.contentModificationDate ?? .distantPast
        }
        let all = places.flatMap { contents($0) }.filter { matches($0, kind: a.text("kind")) && !["crdownload", "download", "part"].contains($0.pathExtension) }
        guard let u = all.max(by: { came($0) < came($1) }) else { throw DirectError(code: "not_found", data: ["missing": .string("latest")]) }
        return u
    }

    /// A folder by name: one of the usual ones, one beside the file, one in the usual ones, else by Spotlight. Calls: contents, spotlight.
    private func folder(_ name: String, near: URL?) async throws -> URL {
        if ["Desktop", "Documents", "Downloads", "Pictures", "Music", "Movies", "Home"].contains(name) { return standard(name) }
        for place in [near?.deletingLastPathComponent(), await here(), standard("Desktop"), standard("Documents"), standard("Downloads"), standard("Home")].compactMap({ $0 }) {
            let all = contents(place).filter(isFolder)
            let hits = FileMatch.best(all.map(\.lastPathComponent), said: name).filter { FileMatch.score(all[$0].lastPathComponent, said: name) >= 3 }
            if let h = hits.first { return all[h] }
        }
        let all = spotlight(name, in: standard("Home")).filter(isFolder)
        let hits = FileMatch.best(all.map(\.lastPathComponent), said: name).map { all[$0] }
        guard hits.count == 1 else { throw DirectError(code: "not_found", data: ["missing": .string(name)]) }
        return hits[0]
    }

    /// Files in a folder and below whose name has these words, from Spotlight's index, at most 200, nothing from Library.
    /// Calls: MDQuery. Needs: Spotlight switched on; empty without it.
    private func spotlight(_ said: String, in place: URL) -> [URL] {
        let words = said.split { !$0.isLetter && !$0.isNumber }.filter { $0.count > 1 }
        guard !words.isEmpty else { return [] }
        let q = words.map { "kMDItemFSName == \"*\($0)*\"cd" }.joined(separator: " && ")
        guard let query = MDQueryCreate(nil, q as CFString, nil, nil) else { return [] }
        MDQuerySetSearchScope(query, [place.path] as CFArray, 0)
        MDQuerySetMaxCount(query, 200)
        guard MDQueryExecute(query, CFOptionFlags(kMDQuerySynchronous.rawValue)) else { return [] }
        let library = standard("Library").path + "/"
        return (0..<MDQueryGetResultCount(query)).compactMap { i in
            let item = Unmanaged<MDItem>.fromOpaque(MDQueryGetResultAtIndex(query, i)).takeUnretainedValue()
            return (MDItemCopyAttribute(item, kMDItemPath) as? String).map { URL(fileURLWithPath: $0) }
        }.filter { !$0.path.hasPrefix(library) && !$0.path.contains("/node_modules/") && !$0.path.contains("/.") }
    }
}
