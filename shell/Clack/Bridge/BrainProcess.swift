// BrainProcess.swift: starts, watches and restarts the Python brain process.
//
// Calls: Foundation Process + Pipe (runs `uv run --project <brain> sidekick-brain ...`),
//     SecRandomCopyBytes (per-launch token), FileHandle (brain.log).
// Needs: uv installed (Homebrew, ~/.local/bin or ~/.cargo/bin); the brain project path from
//     SIDEKICK_BRAIN_PROJECT, Info.plist SidekickBrainProject (set by build_app.sh) or the
//     bundle's Resources/brain; brain/sidekick_brain/__main__.py printing READY port=<n>.
// Used by: App/AppDelegate.swift (start / stop; onEndpoint connects BrainClient).

import Foundation

/// Launches and supervises the Python brain (BUILD.md 4.4).
///
/// Production: `uv run --project <brain> sidekick-brain --port 0 --token <random>`,
/// reading `READY port=<n>` from stdout. Development: set SIDEKICK_BRAIN_URL and
/// SIDEKICK_BRAIN_TOKEN to connect to a brain you run yourself.
final class BrainProcess {
    /// Where to connect: ws://127.0.0.1:<port>/ws and the bearer token.
    struct Endpoint { let url: URL; let token: String }

    var onEndpoint: ((Endpoint) -> Void)?
    var onFailure: ((String) -> Void)?

    private var process: Process?
    private var restarts: [Date] = []
    private var stopping = false
    private let token = BrainProcess.randomToken()
    private(set) var external = false

    /// 24 random bytes, URL-safe base64. Calls: SecRandomCopyBytes. Needs: nothing.
    static func randomToken() -> String {
        var bytes = [UInt8](repeating: 0, count: 24)
        _ = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)
        return Data(bytes).base64EncodedString().replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "+", with: "-")
    }

    /// Use SIDEKICK_BRAIN_URL / SIDEKICK_BRAIN_TOKEN if set (external dev brain), else launch.
    /// Calls: launch, onEndpoint. Needs: nothing.
    func start() {
        let env = ProcessInfo.processInfo.environment
        if let s = env["SIDEKICK_BRAIN_URL"], let url = URL(string: s) {
            external = true
            onEndpoint?(Endpoint(url: url, token: env["SIDEKICK_BRAIN_TOKEN"] ?? "dev"))
            return
        }
        launch()
    }

    /// Terminate the brain (no restart). Calls: Process.terminate. Needs: nothing.
    func stop() {
        stopping = true
        process?.terminate()
    }

    private var relaunchPending = false
    /// The write end of the brain's stdin. The brain exits when it closes, so a
    /// crashed or force-quit app never leaves an orphaned brain behind.
    private var lifeline: Pipe?

    /// Locate the brain project folder. Calls: ProcessInfo, Bundle.main. Needs: one of the sources above.
    private func brainProject() -> String? {
        let env = ProcessInfo.processInfo.environment
        if let p = env["SIDEKICK_BRAIN_PROJECT"] { return p }
        if let p = Bundle.main.object(forInfoDictionaryKey: "SidekickBrainProject") as? String, !p.isEmpty { return p }
        if let r = Bundle.main.resourceURL?.appendingPathComponent("brain").path,
           FileManager.default.fileExists(atPath: r + "/pyproject.toml") { return r }
        return nil
    }

    /// Find the uv executable in the usual install locations. Calls: FileManager. Needs: nothing.
    static func findUV() -> String? {
        let candidates = ["/opt/homebrew/bin/uv", "/usr/local/bin/uv",
                          NSHomeDirectory() + "/.local/bin/uv", NSHomeDirectory() + "/.cargo/bin/uv"]
        return candidates.first { FileManager.default.isExecutableFile(atPath: $0) }
    }

    /// Open ~/Library/Logs/Sidekick/brain.log for appending (the brain's stderr). Calls: FileManager, FileHandle. Needs: nothing.
    private func logHandle() -> FileHandle? {
        let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Sidekick")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let f = dir.appendingPathComponent("brain.log")
        if !FileManager.default.fileExists(atPath: f.path) { FileManager.default.createFile(atPath: f.path, contents: nil) }
        let h = try? FileHandle(forWritingTo: f)
        h?.seekToEndOfFile()
        return h
    }

    /// Launch the brain (at most 3 restarts a minute, then a 60 s back-off), read READY from
    /// stdout, pipe stderr to brain.log, hold stdin as the lifeline, relaunch when it exits.
    /// Calls: brainProject, findUV, logHandle, Process.run, onEndpoint, onFailure.
    /// Needs: uv and the brain project.
    private func launch() {
        relaunchPending = false
        if let p = process, p.isRunning { return }
        guard let project = brainProject() else { onFailure?("Brain project not found"); return }
        guard let uv = BrainProcess.findUV() else { onFailure?("uv is not installed (brew install uv)"); return }
        let now = Date()
        restarts = restarts.filter { now.timeIntervalSince($0) < 60 }
        if restarts.count >= 3 {
            onFailure?("The brain keeps crashing. See ~/Library/Logs/Sidekick/brain.log")
            DispatchQueue.main.asyncAfter(deadline: .now() + 60) { [weak self] in self?.restarts.removeAll(); self?.launch() }
            return
        }
        restarts.append(now)
        let p = Process()
        p.executableURL = URL(fileURLWithPath: uv)
        var args = ["run", "--project", project, "sidekick-brain", "--port", "0", "--token", token, "--exit-on-stdin-eof"]
        // Development hook, e.g. SIDEKICK_BRAIN_EXTRA_ARGS="--no-models" for UI and recovery tests.
        if let extra = ProcessInfo.processInfo.environment["SIDEKICK_BRAIN_EXTRA_ARGS"] {
            args += extra.split(separator: " ").map(String.init)
        }
        p.arguments = args
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:" + (env["PATH"] ?? "")
        env["PYTHONUNBUFFERED"] = "1"
        p.environment = env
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
                NSLog("Sidekick: brain exited with status \(proc.terminationStatus), restarting")
                self.onFailure?("Brain stopped, restarting")
                self.relaunchPending = true
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.launch() }
            }
        }
        do {
            try p.run()
            process = p
        } catch {
            onFailure?("Could not start the brain: \(error.localizedDescription)")
        }
    }
}
