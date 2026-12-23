// BrainClient.swift: the shell's WebSocket connection to the brain.
//
// Calls: URLSessionWebSocketTask, BrainMessage.decode / encodeShellMessage (Core/Messages.swift).
// Needs: an endpoint (URL + token) from BrainProcess (Bridge/BrainProcess.swift); the brain's
//     /ws route (brain/clack_brain/server.py).
// Used by: App/AppDelegate.swift (connect, hello), App/TurnController.swift (all turn messages
//     and audio).

import Foundation
import ClackCore

/// WebSocket client to the brain (BUILD.md 6.1). JSON text frames + binary audio.
final class BrainClient: NSObject, URLSessionWebSocketDelegate {
    var onMessage: ((BrainMessage) -> Void)?
    var onConnected: (() -> Void)?
    var onDisconnected: ((String) -> Void)?
    /// The brain has not answered for `patience` seconds although the connection stands: it hangs.
    var onHung: (() -> Void)?
    /// Long enough for the longest thing that ever holds the brain's event loop (loading a model from a slow disk).
    static let patience: TimeInterval = 25
    private var pinger: Timer?
    private var answered = ProcessInfo.processInfo.systemUptime

    private var session: URLSession!
    private var task: URLSessionWebSocketTask?
    private var endpoint: BrainProcess.Endpoint?
    private(set) var connected = false
    private var reconnectWork: DispatchWorkItem?
    private let sendQueue = DispatchQueue(label: "clack.ws.send")

    /// Create the URLSession (delegate callbacks on the main queue). Calls: URLSession. Needs: nothing.
    override init() {
        super.init()
        let cfg = URLSessionConfiguration.default
        cfg.timeoutIntervalForRequest = 30
        session = URLSession(configuration: cfg, delegate: self, delegateQueue: OperationQueue.main)
    }

    /// Open (or reopen) the socket with the bearer token and start receiving. Calls: webSocketTask, receive. Needs: an endpoint.
    func connect(_ ep: BrainProcess.Endpoint) {
        endpoint = ep
        reconnectWork?.cancel()
        task?.cancel(with: .goingAway, reason: nil)
        var req = URLRequest(url: ep.url)
        req.setValue("Bearer \(ep.token)", forHTTPHeaderField: "Authorization")
        let t = session.webSocketTask(with: req)
        t.maximumMessageSize = 64 * 1024 * 1024
        task = t
        t.resume()
        receive(t)
    }

    /// Reconnect after 1 s (once at a time). Calls: connect. Needs: the last endpoint.
    private func scheduleReconnect(_ reason: String) {
        guard reconnectWork == nil else { return }
        let w = DispatchWorkItem { [weak self] in
            self?.reconnectWork = nil
            if let ep = self?.endpoint { self?.connect(ep) }
        }
        reconnectWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0, execute: w)
    }

    /// Receive loop: decode each frame, keep receiving, mark disconnected on failure. Calls: dispatch, markDisconnected. Needs: nothing.
    private func receive(_ t: URLSessionWebSocketTask) {
        t.receive { [weak self] result in
            guard let self, t === self.task else { return }
            switch result {
            case .success(let msg):
                switch msg {
                case .string(let s):
                    if let d = s.data(using: .utf8) { self.dispatch(d) }
                case .data(let d):
                    self.dispatch(d)
                @unknown default: break
                }
                self.receive(t)
            case .failure(let err):
                self.markDisconnected(err.localizedDescription)
            }
        }
    }

    /// Decode a brain message and deliver it on the main queue. Calls: BrainMessage.decode, onMessage. Needs: nothing.
    private func dispatch(_ data: Data) {
        do {
            let m = try BrainMessage.decode(data)
            DispatchQueue.main.async { self.onMessage?(m) }
        } catch {
            NSLog("Clack: undecodable brain message: \(error)")
        }
    }

    /// Report the disconnect once and schedule a reconnect. Calls: onDisconnected, scheduleReconnect. Needs: nothing.
    private func markDisconnected(_ reason: String) {
        if connected {
            connected = false
            DispatchQueue.main.async { self.onDisconnected?(reason) }
        }
        scheduleReconnect(reason)
    }

    /// Encode and send a shell message as a JSON text frame. Calls: encodeShellMessage. Needs: an open socket.
    func send<M: ShellMessage>(_ m: M) {
        guard let t = task else { return }
        sendQueue.async {
            guard let data = try? encodeShellMessage(m), let s = String(data: data, encoding: .utf8) else { return }
            t.send(.string(s)) { err in if let err { NSLog("Clack: send failed: \(err.localizedDescription)") } }
        }
    }

    /// Send a 20 ms PCM16 audio frame as a binary frame. Calls: URLSessionWebSocketTask.send. Needs: a connected socket.
    func sendAudio(_ frame: Data) {
        guard let t = task, connected else { return }
        sendQueue.async { t.send(.data(frame)) { _ in } }
    }

    // MARK: URLSessionWebSocketDelegate

    /// Socket opened. Calls: onConnected (AppDelegate sends hello). Needs: nothing.
    func urlSession(_ session: URLSession, webSocketTask: URLSessionWebSocketTask, didOpenWithProtocol protocol: String?) {
        guard webSocketTask === task else { return }
        connected = true
        answered = ProcessInfo.processInfo.systemUptime
        watch(webSocketTask)
        onConnected?()
    }

    /// Ask every 5 s whether the brain is still there. systemUptime stands still while the Mac sleeps, so sleep is not a hang.
    /// Calls: URLSessionWebSocketTask.sendPing, onHung.
    private func watch(_ t: URLSessionWebSocketTask) {
        pinger?.invalidate()
        pinger = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] timer in
            guard let self, t === self.task, self.connected else { timer.invalidate(); return }
            if ProcessInfo.processInfo.systemUptime - self.answered > Self.patience {
                timer.invalidate()
                NSLog("Clack: the brain hangs")
                self.onHung?()
                return
            }
            t.sendPing { [weak self] err in
                guard err == nil else { return }
                DispatchQueue.main.async { self?.answered = ProcessInfo.processInfo.systemUptime }
            }
        }
    }

    /// Socket closed by the brain. Calls: markDisconnected. Needs: nothing.
    func urlSession(_ session: URLSession, webSocketTask: URLSessionWebSocketTask, didCloseWith closeCode: URLSessionWebSocketTask.CloseCode, reason: Data?) {
        guard webSocketTask === task else { return }
        markDisconnected("closed \(closeCode.rawValue)")
    }

    /// Task ended with an error. Calls: markDisconnected. Needs: nothing.
    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard task === self.task else { return }
        markDisconnected(error?.localizedDescription ?? "completed")
    }
}
