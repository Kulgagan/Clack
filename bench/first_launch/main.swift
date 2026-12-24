// main.swift: the app's own start-up code (BrainProcess, BrainClient) without its windows, for bench/first_launch.sh.
//
// It runs inside a real release build, in place of the app's executable, with an empty home folder: the engine is fetched and set up, the
// brain starts, the models load. Then it sets a setting, or checks that the one from last time is still there, and quits.
//
// Usage: Clack set|expect <speed>
// Calls: BrainProcess, BrainClient. Needs: the bundled brain and uv.

import AppKit
import ClackCore

signal(SIGPIPE, SIG_IGN)
let t0 = Date(), mode = CommandLine.arguments[1], speed = CommandLine.arguments[2]
func say(_ s: String) { print(String(format: "%7.1f s  ", Date().timeIntervalSince(t0)) + s); fflush(stdout) }
let brain = BrainProcess(), client = BrainClient()
var home: URL?, ready = false, told = ""

func finish(_ ok: Bool, _ why: String) {
    say((ok ? "OK: " : "WRONG: ") + why)
    brain.stop()
    DispatchQueue.main.asyncAfter(deadline: .now() + 2) { exit(ok ? 0 : 1) }
}

/// Change or read the voice's speed the way the Home window does. Calls: URLSession.
func check() {
    guard let home, let token = URLComponents(url: home, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "token" })?.value else { return finish(false, "no address for Home") }
    var r = URLRequest(url: home.deletingLastPathComponent().appendingPathComponent(mode == "set" ? "api/settings" : "api/state"))
    r.setValue(token, forHTTPHeaderField: "X-Clack-Token")
    if mode == "set" {
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = Data("{\"key\": \"voice.speed\", \"value\": \(speed)}".utf8)
    }
    URLSession.shared.dataTask(with: r) { d, _, e in
        let o = d.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
        let now = mode == "set" ? o?["value"] : ((o?["settings"] as? [String: Any])?["voice"] as? [String: Any])?["speed"]
        DispatchQueue.main.async { finish("\(now ?? "")" == speed, "voice speed is \(now ?? "unknown"), wanted \(speed)\(e.map { " (\($0.localizedDescription))" } ?? "")") }
    }.resume()
}

brain.onSetup = { step, summary in
    if summary != told { told = summary; say("setting up: \(summary)") }
}
brain.onSetupFailed = { say("shown to the user: \($0)") }
brain.onFailure = { say("shown to the user: \($0)") }
brain.onEndpoint = { client.connect($0) }
client.onConnected = {
    say("engine answers")
    client.send(Hello(shellVersion: "test", displays: [], permissions: PermissionsInfo(screen: true, mic: true, ax: true, inputMonitoring: true)))
}
client.onMessage = { m in
    switch m {
    case .homeURL(let h): home = URL(string: h.url)
    case .status(let s):
        if s.state == "idle", !ready { ready = true; say("ready to talk"); check() }
        if s.state == "error" { say("shown to the user: \(s.detail ?? "")") }
    default: break
    }
}
brain.start()
RunLoop.main.run(until: Date().addingTimeInterval(1200))
finish(false, "not ready after 20 minutes")
