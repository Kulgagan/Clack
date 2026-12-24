// BrainProcess.swift: sets up (downloadable app), starts, watches and restarts the Python brain process.
//
// Calls: Foundation Process + Pipe (runs `uv run --project <brain> clack-brain ...`), UVSyncProgress
//     (first-launch setup progress), proc_pid_rusage (uv's disk writes), URL resource values (free
//     disk space), SecRandomCopyBytes (per-launch token), FileHandle (engine.log).
// Needs: the brain project path from CLACK_BRAIN_PROJECT, Info.plist ClackBrainProject (set by
//     build_app.sh) or the bundle's Resources/brain; uv, bundled in Contents/MacOS (the released
//     app, scripts/build-release.sh) or installed (Homebrew, ~/.local/bin or ~/.cargo/bin);
//     brain/clack_brain/__main__.py printing READY port=<n>.
// Used by: App/AppDelegate.swift (start / stop; onEndpoint connects BrainClient; onSetup and
//     onSetupFailed fill the first window's Engine row).

import Darwin
import Foundation
import ClackCore

/// Launches and supervises the Python brain (BUILD.md 4.4).
///
/// Development: `uv run --project <brain> clack-brain --port 0 --token-stdin`, reading
/// `READY port=<n>` from stdout; or set CLACK_BRAIN_URL and CLACK_BRAIN_TOKEN to connect to a brain
/// you run yourself.
///
/// The downloadable app (brain bundled in Resources, uv in Contents/MacOS) first runs
/// `uv sync --frozen --active --no-dev` once per launch, which on the first launch downloads Python
/// and the brain's libraries (about 500 MB) with progress for the first window, and after an update
/// fetches whatever changed. The bundle is never written to: the environment lives in Application
/// Support (VIRTUAL_ENV + --active), Python in Application Support, uv's cache and bytecode in
/// Caches. A failed setup (offline, disk full) is tried again after 10 s, then up to every 2 min.
final class BrainProcess {
    /// Where to connect: ws://127.0.0.1:<port>/ws and the bearer token.
    struct Endpoint { let url: URL; let token: String }

    var onEndpoint: ((Endpoint) -> Void)?
    var onFailure: ((String) -> Void)?
    /// First-launch setup moved on: the Engine row and a one-line summary. Only called when uv has
    /// work to do, so a normal launch shows nothing.
    var onSetup: ((ModelStep, String) -> Void)?
    /// Setup stopped with this sentence; it is tried again by itself.
    var onSetupFailed: ((String) -> Void)?

    /// Free space the first setup needs (Python, libraries, uv's cache), with room to spare.
    static let setupBytes: Int64 = 2_500_000_000

    private var process: Process?
    private var restarts: [Date] = []
    private var stopping = false
    private let token = BrainProcess.randomToken()

    private var setupDone = false
    private var setupProcess: Process?
    private var setupProgress = UVSyncProgress()
    private var setupBuffer = Data()
    private var setupTimer: Timer?
    private var setupDelay: TimeInterval = 10

    /// 24 random bytes, URL-safe base64. Calls: SecRandomCopyBytes. Needs: nothing.
    static func randomToken() -> String {
        var bytes = [UInt8](repeating: 0, count: 24)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        return Data(bytes).base64EncodedString().replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "+", with: "-")
    }

    /// Use CLACK_BRAIN_URL / CLACK_BRAIN_TOKEN if set (external dev brain), else launch.
    /// Calls: launch, onEndpoint. Needs: nothing.
    func start() {
        let env = ProcessInfo.processInfo.environment
        if let s = env["CLACK_BRAIN_URL"], let url = URL(string: s) {
            onEndpoint?(Endpoint(url: url, token: env["CLACK_BRAIN_TOKEN"] ?? "dev"))
            return
        }
        launch()
    }

    /// Terminate the setup and the brain (no restart). Calls: Process.terminate. Needs: nothing.
    func stop() {
        stopping = true
        setupProcess?.terminate()
        process?.terminate()
    }

    /// Stop a brain that hangs, for good; the termination handler starts a new one. Calls: kill. Needs: nothing.
    func restart(why: String) {
        guard let p = process, p.isRunning, !stopping else { return }
        NSLog("Clack: restarting the brain: \(why)")
        // uv is only the parent: the Python under it is what hangs, with 9 GB in its hands, and it does not listen to anything softer.
        for pid in Self.family(of: p.processIdentifier).reversed() { kill(pid, SIGKILL) }
    }

    /// A process and everything it started, parents first. Calls: proc_listchildpids. Needs: nothing.
    static func family(of pid: pid_t) -> [pid_t] {
        var kids = [pid_t](repeating: 0, count: 64)
        let n = proc_listchildpids(pid, &kids, Int32(kids.count * MemoryLayout<pid_t>.size))
        return [pid] + kids.prefix(max(0, Int(n))).filter { $0 > 0 }.flatMap { family(of: $0) }
    }

    private var relaunchPending = false
    /// The write end of the brain's stdin. The brain exits when it closes, so a
    /// crashed or force-quit app never leaves an orphaned brain behind.
    private var lifeline: Pipe?

    /// Locate the brain project folder. Calls: ProcessInfo, Bundle.main. Needs: one of the sources above.
    private func brainProject() -> String? {
        let env = ProcessInfo.processInfo.environment
        if let p = env["CLACK_BRAIN_PROJECT"] { return p }
        if let p = Bundle.main.object(forInfoDictionaryKey: "ClackBrainProject") as? String, !p.isEmpty { return p }
        if let r = Bundle.main.resourceURL?.appendingPathComponent("brain").path,
           FileManager.default.fileExists(atPath: r + "/pyproject.toml") { return r }
        return nil
    }

    /// Find uv: the copy in Contents/MacOS (the downloadable app) or the usual install locations,
    /// the bundled one first when `preferBundled`. Calls: Bundle.main, FileManager. Needs: nothing.
    static func findUV(preferBundled: Bool = false) -> String? {
        let bundled = Bundle.main.url(forAuxiliaryExecutable: "uv")?.path
        let installed = ["/opt/homebrew/bin/uv", "/usr/local/bin/uv",
                         NSHomeDirectory() + "/.local/bin/uv", NSHomeDirectory() + "/.cargo/bin/uv"]
        let candidates = preferBundled ? [bundled].compactMap { $0 } + installed : installed + [bundled].compactMap { $0 }
        return candidates.first { FileManager.default.isExecutableFile(atPath: $0) }
    }

    /// The environment for uv and the brain. For the bundled brain it points uv at Clack's own
    /// folders, so nothing is written inside the app and nothing depends on a Python the user has.
    /// Calls: ProcessInfo, NSHomeDirectory. Needs: nothing.
    static func environment(bundled: Bool) -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (env["PATH"] ?? "")
        env["PYTHONUNBUFFERED"] = "1"
        // macOS keeps large blocks that a program has freed, in case it wants them again: 0.8 GB of old screenshots after an hour,
        // and nothing gives them back later. Without that a screenshot takes 5 ms longer.
        env["MallocLargeCache"] = "0"
        if bundled {
            let support = NSHomeDirectory() + "/Library/Application Support/Clack"
            let caches = NSHomeDirectory() + "/Library/Caches/Clack"
            env["VIRTUAL_ENV"] = support + "/brain-venv"
            env["UV_PYTHON_INSTALL_DIR"] = support + "/python"
            env["UV_PYTHON_PREFERENCE"] = "only-managed"  // never a Homebrew Python that an upgrade can remove
            env["UV_PYTHON_DOWNLOADS"] = "automatic"
            env["UV_CACHE_DIR"] = caches + "/uv"
            env["PYTHONPYCACHEPREFIX"] = caches + "/pycache"
        }
        return env
    }

    /// Where the brain keeps settings, memory and numbers (settings.app_support_dir). Calls: nothing.
    static var dataFolder: URL {
        if let own = ProcessInfo.processInfo.environment["CLACK_HOME"], !own.isEmpty { return URL(fileURLWithPath: own) }
        return FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Clack")
    }

    /// ~/Library/Logs/Clack, readable for this user only. The brain keeps brain.log there itself, at most 4 files of 2 MB.
    static let logFolder = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Clack")

    /// A small log for what does not go through the brain's own: uv's messages, and the last words of a crash (engine.log). It
    /// starts anew once it is past 1 MB, with the one before kept. Calls: FileManager, FileHandle. Needs: nothing.
    private func logHandle() -> FileHandle? {
        let fm = FileManager.default, f = Self.logFolder.appendingPathComponent("engine.log"), old = Self.logFolder.appendingPathComponent("engine.1.log")
        try? fm.createDirectory(at: Self.logFolder, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        if let size = (try? fm.attributesOfItem(atPath: f.path))?[.size] as? Int, size > 1_000_000 {
            try? fm.removeItem(at: old)
            try? fm.moveItem(at: f, to: old)
        }
        if !fm.fileExists(atPath: f.path) { fm.createFile(atPath: f.path, contents: nil, attributes: [.posixPermissions: 0o600]) }
        let h = try? FileHandle(forWritingTo: f)
        h?.seekToEndOfFile()
        return h
    }

    /// Launch the brain (at most 3 restarts a minute, then a 60 s back-off), read READY from
    /// stdout, pipe stderr to engine.log, hold stdin as the lifeline, relaunch when it exits.
    /// The bundled brain is set up first (runSetup), once per app launch.
    /// Calls: brainProject, findUV, runSetup, environment, logHandle, Process.run, onEndpoint, onFailure.
    /// Needs: uv and the brain project.
    private func launch() {
        relaunchPending = false
        if let p = process, p.isRunning { return }
        if setupProcess != nil { return }
        guard let project = brainProject() else { onFailure?("Clack's engine is missing. Install Clack again."); return }
        let bundled = project.hasPrefix(Bundle.main.bundlePath + "/")
        guard let uv = BrainProcess.findUV(preferBundled: bundled) else { onFailure?("Clack's engine can't be set up: its installer (uv) is missing. Install Clack again."); return }
        if bundled && !setupDone {
            runSetup(uv: uv, project: project)
            return
        }
        let now = Date()
        restarts = restarts.filter { now.timeIntervalSince($0) < 60 }
        if restarts.count >= 3 {
            onFailure?("Clack's engine keeps stopping. Clack tries again every minute. If this stays, choose \u{201C}Save a bug report\u{201D} in Clack's menu.")
            DispatchQueue.main.asyncAfter(deadline: .now() + 60) { [weak self] in self?.restarts.removeAll(); self?.launch() }
            return
        }
        restarts.append(now)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: uv)
        // The bundled brain was just synced (runSetup): run it from that environment as it is.
        var args = ["run"] + (bundled ? ["--active", "--no-sync"] : [])
            + ["--project", project, "clack-brain", "--port", "0", "--token-stdin", "--exit-on-stdin-eof",
               "--log-file", Self.logFolder.appendingPathComponent("brain.log").path]
        // Development hook, e.g. CLACK_BRAIN_EXTRA_ARGS="--no-models" for UI and recovery tests.
        if let extra = ProcessInfo.processInfo.environment["CLACK_BRAIN_EXTRA_ARGS"] {
            args += extra.split(separator: " ").map(String.init)
        }
        p.arguments = args
        p.environment = BrainProcess.environment(bundled: bundled)
        let out = Pipe()
        p.standardOutput = out
        let life = Pipe()
        p.standardInput = life
        lifeline = life
        p.standardError = logHandle() ?? FileHandle.nullDevice
        var buffer = Data()
        var announced = false
        out.fileHandleForReading.readabilityHandler = { [weak self] h in
            let chunk = h.availableData
            if chunk.isEmpty { h.readabilityHandler = nil; return }
            guard !announced else { return }
            buffer.append(chunk)
            guard let text = String(data: buffer, encoding: .utf8) else { return }
            for line in text.split(separator: "\n") where line.hasPrefix("READY port=") {
                if let port = Int(line.dropFirst("READY port=".count).trimmingCharacters(in: .whitespaces)),
                   let url = URL(string: "ws://127.0.0.1:\(port)/ws"), let self {
                    announced = true
                    let token = self.token
                    DispatchQueue.main.async { self.onEndpoint?(Endpoint(url: url, token: token)) }
                }
            }
        }
        p.terminationHandler = { [weak self] proc in
            guard let self else { return }
            DispatchQueue.main.async {
                if self.stopping || self.relaunchPending { return }
                NSLog("Clack: brain exited with status \(proc.terminationStatus), restarting")
                self.onFailure?("Clack's engine is starting again...")
                self.relaunchPending = true
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.launch() }
            }
        }
        do {
            try p.run()
            process = p
            // The token goes in here and not on the command line, which every user of this Mac can read.
            try? life.fileHandleForWriting.write(contentsOf: Data((token + "\n").utf8))
        } catch {
            NSLog("Clack: could not start the brain: \(error)")
            onFailure?("Clack's engine could not be started. Quit and reopen Clack; if that does not help, install it again.")
        }
    }

    // MARK: - First-launch setup (the downloadable app)

    /// Bring the bundled brain's Python environment up to date with `uv sync`, reporting progress
    /// (its stderr through UVSyncProgress, its disk writes twice a second), then launch the brain.
    /// A first setup checks the disk space first. Its output is appended to engine.log as well.
    /// Calls: environment, freeDiskBytes, setupFailed, logHandle, bytesWritten, reportSetup, launch.
    /// Needs: the bundled uv; network on the first launch and after updates that add libraries.
    private func runSetup(uv: String, project: String) {
        let env = BrainProcess.environment(bundled: true)
        let firstTime = !FileManager.default.fileExists(atPath: (env["VIRTUAL_ENV"] ?? "") + "/pyvenv.cfg")
        if firstTime, let free = BrainProcess.freeDiskBytes(), free < BrainProcess.setupBytes {
            setupFailed("Not enough disk space: Clack needs about \(BrainProcess.gb(BrainProcess.setupBytes)) to set up "
                        + "and \(BrainProcess.gb(free)) is free. Free up some space and Clack will try again.")
            return
        }
        setupProgress = UVSyncProgress()
        setupBuffer = Data()
        let p = Process()
        p.executableURL = URL(fileURLWithPath: uv)
        p.arguments = ["sync", "--frozen", "--active", "--no-dev", "--project", project]
        p.environment = env
        p.standardInput = FileHandle.nullDevice
        let log = logHandle()
        p.standardOutput = log ?? FileHandle.nullDevice
        let err = Pipe()
        p.standardError = err
        err.fileHandleForReading.readabilityHandler = { [weak self] h in
            let chunk = h.availableData
            if chunk.isEmpty { h.readabilityHandler = nil; return }
            log?.write(chunk)
            DispatchQueue.main.async { self?.readSetup(chunk) }
        }
        p.terminationHandler = { [weak self] proc in
            // The last stderr lines can still be on their way: read them before deciding.
            err.fileHandleForReading.readabilityHandler = nil
            let rest = err.fileHandleForReading.readDataToEndOfFile()
            if !rest.isEmpty { log?.write(rest) }
            DispatchQueue.main.async { self?.setupEnded(status: proc.terminationStatus, rest: rest) }
        }
        do {
            try p.run()
        } catch {
            NSLog("Clack: setup could not start: \(error)")
            setupFailed("Clack's setup could not start. Install Clack again if this stays.")
            return
        }
        setupProcess = p
        setupTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
            guard let self, let p = self.setupProcess, p.isRunning,
                  let w = BrainProcess.bytesWritten(pid: p.processIdentifier) else { return }
            self.setupProgress.setWritten(w)
            self.reportSetup()
        }
    }

    /// Feed whole stderr lines to the progress and report. Calls: UVSyncProgress.feed, reportSetup.
    /// Needs: the main queue.
    private func readSetup(_ chunk: Data) {
        setupBuffer.append(chunk)
        while let nl = setupBuffer.firstIndex(of: 0x0A) {
            setupProgress.feed(String(decoding: setupBuffer[setupBuffer.startIndex..<nl], as: UTF8.self))
            setupBuffer.removeSubrange(setupBuffer.startIndex...nl)
        }
        reportSetup()
    }

    /// uv exited: on success mark the row ready and launch the brain; otherwise say why and retry.
    /// Calls: readSetup, UVSyncProgress.finish, reportSetup, launch, setupFailed. Needs: the main queue.
    private func setupEnded(status: Int32, rest: Data) {
        setupTimer?.invalidate()
        setupTimer = nil
        setupProcess = nil
        if !rest.isEmpty { readSetup(rest + Data([0x0A])) }
        if stopping { return }
        if status == 0 {
            setupProgress.finish()
            reportSetup()
            setupDone = true
            setupDelay = 10
            launch()
        } else if setupProgress.noSpace {
            setupFailed("Not enough disk space to set up Clack. Free up some space and Clack will try again.")
        } else {
            setupFailed("Could not download Clack's engine. Check your internet connection; Clack will try again shortly.")
        }
    }

    /// Show the Engine row once uv has work to do. Calls: onSetup. Needs: nothing.
    private func reportSetup() {
        guard setupProgress.hasWork else { return }
        onSetup?(setupProgress.step(), setupProgress.summary)
    }

    /// Report a failed setup and try again after setupDelay (doubling, at most 2 min).
    /// Calls: onSetupFailed, launch. Needs: nothing.
    private func setupFailed(_ message: String) {
        NSLog("Clack: setup failed: \(message)")
        onSetupFailed?(message)
        let delay = setupDelay
        setupDelay = min(setupDelay * 2, 120)
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { [weak self] in
            guard let self, !self.stopping else { return }
            self.launch()
        }
    }

    /// Bytes a process has written to disk so far. Calls: proc_pid_rusage. Needs: a live pid of ours.
    static func bytesWritten(pid: pid_t) -> Int? {
        var info = rusage_info_v2()
        let r = withUnsafeMutablePointer(to: &info) { ptr in
            ptr.withMemoryRebound(to: rusage_info_t?.self, capacity: 1) { proc_pid_rusage(pid, RUSAGE_INFO_V2, $0) }
        }
        return r == 0 ? Int(info.ri_diskio_byteswritten) : nil
    }

    /// Free space on the home volume as Finder counts it (including space macOS can purge).
    /// Calls: URL.resourceValues. Needs: nothing.
    static func freeDiskBytes() -> Int64? {
        let url = URL(fileURLWithPath: NSHomeDirectory())
        return (try? url.resourceValues(forKeys: [.volumeAvailableCapacityForImportantUsageKey]))?.volumeAvailableCapacityForImportantUsage
    }

    /// "2.5 GB" (decimal, like Finder). Calls: nothing. Needs: nothing.
    static func gb(_ n: Int64) -> String { String(format: "%.1f GB", Double(n) / 1e9) }
}
