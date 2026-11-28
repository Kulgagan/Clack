// UVSyncProgress.swift: turns `uv sync` output into the "Engine" download bar of the first window.
//
// The downloadable app sets up its Python brain on first launch (Bridge/BrainProcess.swift runs
// `uv sync`). Not on a terminal, uv prints one line per package over 1 MiB as its download starts,
// "Downloading torch (132.1MiB)", then " Downloaded torch" when it has landed, then
// "Prepared N packages" and "Installed N packages". A launch with nothing to do prints only
// "Checked N packages".
//
// Finished packages alone make a jumpy bar (torch is a quarter of the total and lands last), so the
// bar also follows the bytes uv has written to disk while it unpacks: about 3.8x the download size
// (measured 2026-11-27 with brain/uv.lock: 1,785 MB written for 471 MB of packages), counted from the
// first package announcement (unpacking Python writes ~70 MB before that). That estimate is
// kept at or above the finished share and below 97% until uv says the downloads are done, and the
// bar never moves backwards. Python itself downloads first, before uv announces any package, so it
// is left out of the total (it would read as "everything landed"); meanwhile the row just says
// Downloading, without a percentage.
//
// Calls: nothing from other Clack files except ModelStep (Messages.swift).
// Needs: uv's stderr lines and, optionally, the uv process's disk writes (proc_pid_rusage).
// Used by: Bridge/BrainProcess.swift (setup step), ClackTests.

import Foundation

/// State of one `uv sync` run as the first window shows it. Calls: nothing. Needs: feed / setWritten.
public struct UVSyncProgress: Sendable, Equatable {
    /// Disk bytes uv writes per byte it downloads (unpacked wheels and Python).
    public static let writeRatio = 3.8
    /// The bar stops here until uv reports the downloads done.
    public static let cap = 0.97

    /// True once uv shows it has something to do (a download, a new environment, an install).
    public private(set) var hasWork = false
    /// All downloads have landed ("Prepared ..." or "Installed ...").
    public private(set) var downloadsDone = false
    /// uv exited successfully.
    public private(set) var finished = false
    /// uv said the disk is full.
    public private(set) var noSpace = false
    /// The bar, 0...1; never decreases.
    public private(set) var fraction: Double = 0
    /// uv is fetching Python (a "cpython-... (download)" line has started and not landed).
    public private(set) var downloadingPython = false

    private var announced: [String: Int] = [:]
    private var landed: Set<String> = []
    private var written = 0
    private var writtenBase: Int?  // disk writes when the first package was announced

    public init() {}

    /// Bytes of every download uv has announced. Calls: nothing. Needs: nothing.
    public var totalBytes: Int { announced.values.reduce(0, +) }
    /// Bytes of the announced downloads that have landed. Calls: nothing. Needs: nothing.
    public var landedBytes: Int { announced.filter { landed.contains($0.key) }.values.reduce(0, +) }

    /// Read one line of uv's stderr. Calls: parseSize, recompute. Needs: nothing.
    public mutating func feed(_ line: String) {
        if line.contains("No space left on device") { noSpace = true }
        let t = line.trimmingCharacters(in: .whitespaces)
        if t.hasPrefix("Downloading "), t.hasSuffix(")"), let open = t.range(of: " (", options: .backwards),
           let size = Self.parseSize(t[open.upperBound..<t.index(before: t.endIndex)]) {
            let name = String(t[t.index(t.startIndex, offsetBy: 12)..<open.lowerBound])
            if Self.isPython(name) {
                downloadingPython = true
            } else {
                announced[name] = size
                if writtenBase == nil { writtenBase = written }
            }
            hasWork = true
        } else if t.hasPrefix("Downloaded ") {
            let name = String(t.dropFirst(11))
            if Self.isPython(name) { downloadingPython = false } else { landed.insert(name) }
        } else if t.hasPrefix("Prepared ") || t.hasPrefix("Installed ") {
            downloadsDone = true
            hasWork = true
        } else if t.hasPrefix("Creating virtual environment") || t.hasPrefix("Building ")
                    || t.hasPrefix("Uninstalled ") || t.hasPrefix("+ ") {
            hasWork = true
        }
        recompute()
    }

    /// The uv process's total disk writes so far. Calls: recompute. Needs: nothing.
    public mutating func setWritten(_ bytes: Int) {
        written = max(written, bytes)
        recompute()
    }

    /// uv exited with status 0: the bar is full. Calls: nothing. Needs: nothing.
    public mutating func finish() {
        finished = true
        downloadsDone = true
        fraction = 1
    }

    /// The row for the first window: downloading with bytes, installing, or ready.
    /// Calls: nothing. Needs: nothing.
    public func step(id: String = "engine", label: String = "Engine", detail: String = "Python and libraries") -> ModelStep {
        if finished { return ModelStep(id: id, label: label, detail: detail, state: "ready") }
        let total = totalBytes
        if total > 0 && !downloadsDone {
            return ModelStep(id: id, label: label, detail: detail, state: "downloading",
                             doneBytes: Int(fraction * Double(total)), totalBytes: total)
        }
        if downloadingPython && !downloadsDone {
            return ModelStep(id: id, label: label, detail: detail, state: "downloading")
        }
        return ModelStep(id: id, label: label, detail: detail, state: "installing")
    }

    /// One line for the menu bar and the first window ("Downloading the engine · 42%").
    /// Calls: step. Needs: nothing.
    public var summary: String {
        switch step().state {
        case "ready": return "Engine ready"
        case "downloading" where totalBytes > 0: return "Downloading the engine \u{00B7} \(min(99, Int(fraction * 100)))%"
        case "downloading": return "Downloading the engine"
        default: return "Installing the engine"
        }
    }

    /// uv's name for a Python download, "cpython-3.12.16-macos-aarch64-none (download)".
    /// Calls: nothing. Needs: nothing.
    static func isPython(_ name: String) -> Bool { name.hasPrefix("cpython-") || name.hasSuffix("(download)") }

    /// "132.1MiB" -> bytes (uv uses binary units). Calls: nothing. Needs: nothing.
    static func parseSize(_ s: Substring) -> Int? {
        let units: [(String, Double)] = [("GiB", 1_073_741_824), ("MiB", 1_048_576), ("KiB", 1024),
                                         ("GB", 1e9), ("MB", 1e6), ("kB", 1e3), ("B", 1)]
        for (unit, scale) in units where s.hasSuffix(unit) {
            guard let n = Double(s.dropLast(unit.count).trimmingCharacters(in: .whitespaces)) else { return nil }
            return Int(n * scale)
        }
        return nil
    }

    /// Move the bar: the disk-write estimate, kept between the landed share and the cap; never back.
    /// Calls: nothing. Needs: nothing.
    private mutating func recompute() {
        guard !finished else { return }
        let total = Double(totalBytes)
        guard total > 0 else { return }
        let low = Double(landedBytes) / total
        let estimate = Double(written - (writtenBase ?? written)) / (Self.writeRatio * total)
        let high = downloadsDone ? 1 : Self.cap
        fraction = max(fraction, min(max(estimate, low), high))
    }
}
