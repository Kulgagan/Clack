import AppKit
import ApplicationServices
import SidekickCore

/// Shell-side coordinator: chord events -> capture + messages; brain messages ->
/// overlays, insertion, prompts (BUILD.md 7.1, 15, 17).
final class TurnController {
    let client: BrainClient
    let tap: EventTap
    let mic = MicCapture()
    let overlay: OverlayManager
    let drive: DriveSession
    var homeURL: URL?
    var onStatus: ((String, String?) -> Void)?
    var onHelloAck: ((HelloAck) -> Void)?
    var onOpenHome: (() -> Void)?

    private struct ShellTurn {
        let id: String
        let mode: String
        let display: DisplayGeometry
        let focused: FocusedElement
        let start: TimeInterval
    }

    private var turn: ShellTurn?
    private var focusedByTurn: [String: FocusedElement] = [:]
    private var brainState = "idle"
    private let textBox = TextBoxPanel()
    private var prompts: [String: PromptPanel] = [:]
    private let editWatcher = EditWatcher()
    private let axQueue = DispatchQueue(label: "sidekick.ax", qos: .userInitiated)
    private var lastAXRefs: [Int: AXUIElement] = [:]
    private var homeCombo: (ModifierSet, String) = ([.control, .command], "a")

    // stroke tracking
    private var mouseMonitor: Any?
    private var trail: [[Double]] = []
    private var strokeStart = 0
    private var lastMoveT: Double = 0
    private var pauseWork: DispatchWorkItem?

    // hands-free dictation
    private var handsFreeTimer: Timer?
    private var lastVoiceAt = Date()
    private var handsFreeStarted = Date()

    init(client: BrainClient, tap: EventTap, overlay: OverlayManager) {
        self.client = client
        self.tap = tap
        self.overlay = overlay
        self.drive = DriveSession(overlay: overlay)
        mic.onFrame = { [weak self] f in self?.client.sendAudio(f) }
        mic.onLevel = { [weak self] l in
            guard let self else { return }
            self.overlay.buddy.view.setLevel(l)
            if l > 0.02 { self.lastVoiceAt = Date() }
        }
        tap.onChord = { [weak self] e in self?.chord(e) }
        tap.onModifiersDown = { [weak self] in if Permissions.mic { self?.mic.arm() } }
        tap.onModifiersUp = { [weak self] in
            guard let self, self.turn == nil || self.turn?.mode == "type" else { return }
            if !self.tap.machine.handsFree { self.mic.disarm() }
        }
        tap.onKeyDown = { [weak self] code, mods in self?.keyDown(code, mods) }
        tap.onPhysicalMouseMove = { [weak self] p in self?.drive.physicalMouseMoved(to: p) }
        textBox.onSubmit = { [weak self] text in self?.submitTyped(text) }
        textBox.onCancel = { [weak self] in self?.endTurn(reason: "cancelled") }
        overlay.onPartClicked = { [weak self] sid, pid in self?.partClicked(sceneId: sid, partId: pid) }
        overlay.onSceneClosed = { [weak self] sid in self?.client.send(SceneClosed(sceneId: sid)) }
        overlay.onCardClosed = { [weak self] cid in self?.client.send(CardClosed(cardId: cid)) }
        overlay.onJobControl = { [weak self] id, action, text in self?.client.send(JobControl(jobId: id, action: action, text: text)) }
        drive.onKilled = { [weak self] reason in self?.client.send(DriveKilled(reason: reason)) }
        drive.onResult = { [weak self] r in self?.client.send(r) }
    }

    var axRefsForDrive: [Int: AXUIElement] { lastAXRefs }

    // MARK: - chords

    private func chord(_ e: ChordEvent) {
        if drive.active, e == .talkBegin || e == .escape { drive.kill(reason: e == .escape ? "escape" : "talk_chord") }
        switch e {
        case .talkBegin: beginTurn(mode: "talk")
        case .talkEnd(let cancelled): endTurn(reason: cancelled ? "cancelled" : "released")
        case .dictateBegin: beginTurn(mode: "dictate")
        case .dictateEnd(let cancelled):
            if tap.machine.handsFree { return }
            endTurn(reason: cancelled ? "cancelled" : "released")
        case .handsFreeStart: beginTurn(mode: "dictate", handsFree: true)
        case .handsFreeStop: stopHandsFree()
        case .typedOpen: openTypedBox()
        case .escape:
            if ["speaking", "thinking"].contains(brainState) || overlay.buddy.isParked {
                client.send(Interrupt(reason: "escape"))
                overlay.clear(turn: nil)
            }
            if textBox.isVisible { textBox.orderOut(nil); endTurn(reason: "cancelled") }
        }
    }

    private func keyDown(_ code: UInt16, _ mods: ModifierSet) {
        // Home hotkey (ctrl+cmd+a by default); observed, not consumed
        if mods == homeCombo.0, let ch = TextInserter.keyCode(for: Character(homeCombo.1)), code == ch {
            onOpenHome?()
        }
    }

    func applySettings(_ values: [String: JSONValue]) {
        let talk = values["hotkeys.talk"]?.stringValue ?? "ctrl+option"
        let dictate = values["hotkeys.dictate"]?.stringValue ?? "fn+ctrl"
        let typed = values["hotkeys.typed"]?.stringValue ?? "ctrl ctrl"
        tap.configure(talk: talk, dictate: dictate, typed: typed)
        if let home = values["hotkeys.home"]?.stringValue {
            let parts = home.lowercased().split(separator: "+").map(String.init)
            if let key = parts.last, key.count == 1 { homeCombo = (ModifierSet.parse(home), key) }
        }
        overlay.captionsEnabled = values["voice.captions"]?.boolValue ?? true
        overlay.buddy.view.setRecordingIndicator(values["debug.save_captures"]?.boolValue ?? false)
    }

    // MARK: - turns

    private func newTurnContext(mode: String) -> ShellTurn {
        let display = Displays.displayUnderMouse() ?? Displays.geometry().first!
        let focused = FocusedElement.capture(display: display)
        return ShellTurn(id: UUID().uuidString, mode: mode, display: display, focused: focused, start: ProcessInfo.processInfo.systemUptime)
    }

    private func beginTurn(mode: String, handsFree: Bool = false) {
        if ["speaking", "thinking"].contains(brainState) { client.send(Interrupt(reason: "new_turn")) }
        if let t = turn, t.mode != "type" { endTurn(reason: "cancelled") }
        let t = newTurnContext(mode: mode)
        if mode == "dictate" && t.focused.info.isSecure {
            showNotice("Not in password fields", near: t)
            if handsFree { tap.stopHandsFree() }
            return
        }
        turn = t
        focusedByTurn[t.id] = t.focused
        trimFocusedCache()
        sendBegin(t)
        mic.startStreaming()
        if mode == "talk" {
            overlay.beginTurn(t.id, display: t.display.id)
            captureScreen(for: t)
            startTrail(t)
        } else {
            showNotice(handsFree ? "Listening (hands-free)..." : "Listening...", near: t, autoHide: nil)
            if handsFree { startHandsFreeTimer() }
        }
    }

    private func sendBegin(_ t: ShellTurn) {
        let front = NSWorkspace.shared.frontmostApplication
        let pid = front?.processIdentifier ?? 0
        let title = AX.focusedWindowTitle(pid: pid)
        client.send(TurnBegin(
            turnId: t.id, mode: t.mode,
            frontmostApp: FrontApp(bundleId: front?.bundleIdentifier ?? "", name: front?.localizedName ?? "", pid: pid),
            windowTitle: title,
            display: TurnDisplay(id: t.display.id, sizePt: [t.display.width, t.display.height], scale: t.display.scale),
            focusedElement: t.focused.info))
    }

    private func captureScreen(for t: ShellTurn) {
        let pid = NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0
        axQueue.async { [weak self] in
            let (els, refs) = AXSnapshot.capture(pid: pid, display: t.display)
            DispatchQueue.main.async {
                self?.lastAXRefs = refs
                self?.client.send(TurnAXSnapshot(turnId: t.id, elements: els))
            }
        }
        let client = self.client
        Task { [weak self] in
            do {
                let shot = try await ScreenCapture.capture(displayId: t.display.id)
                let msg = TurnScreenshot(turnId: t.id, full: ScreenImage(jpegB64: shot.jpeg.base64EncodedString(), wPx: shot.wPx, hPx: shot.hPx))
                client.send(msg)
            } catch {
                DispatchQueue.main.async {
                    self?.showError("Screen capture failed. Check Screen Recording in System Settings.", action: { Permissions.open(.screen) })
                }
            }
        }
    }

    private func endTurn(reason: String) {
        guard let t = turn else { return }
        turn = nil
        mic.stopStreaming()
        mic.disarm()
        stopTrail(final: true, turn: t)
        handsFreeTimer?.invalidate()
        client.send(TurnEnd(turnId: t.id, reason: reason))
        if t.mode == "dictate" {
            if reason == "cancelled" { overlay.bubble.hide() } else { showNotice("Transcribing...", near: t, autoHide: 8) }
        }
    }

    private func stopHandsFree() {
        tap.stopHandsFree()
        endTurn(reason: "released")
    }

    private func startHandsFreeTimer() {
        handsFreeStarted = Date()
        lastVoiceAt = Date()
        handsFreeTimer?.invalidate()
        handsFreeTimer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            guard let self else { return }
            if Date().timeIntervalSince(self.lastVoiceAt) > 60 || Date().timeIntervalSince(self.handsFreeStarted) > 600 {
                self.stopHandsFree()
            }
        }
    }

    private func openTypedBox() {
        let t = newTurnContext(mode: "type")
        turn = t
        focusedByTurn[t.id] = t.focused
        sendBegin(t)
        overlay.beginTurn(t.id, display: t.display.id)
        captureScreen(for: t)
        textBox.present(onDisplay: t.display)
    }

    private func submitTyped(_ text: String) {
        guard let t = turn, t.mode == "type" else { return }
        client.send(TurnText(turnId: t.id, text: text))
        turn = nil
        client.send(TurnEnd(turnId: t.id, reason: "submitted"))
    }

    private func partClicked(sceneId: String, partId: String) {
        let t = newTurnContext(mode: "part_click")
        focusedByTurn[t.id] = t.focused
        sendBegin(t)
        overlay.beginTurn(t.id, display: t.display.id)
        client.send(PartClicked(turnId: t.id, sceneId: sceneId, partId: partId))
    }

    private func trimFocusedCache() {
        if focusedByTurn.count > 30 { focusedByTurn.removeAll() }
    }

    // MARK: - stroke trail (BUILD.md 12)

    private func startTrail(_ t: ShellTurn) {
        trail.removeAll()
        strokeStart = 0
        lastMoveT = 0
        let handler: (NSEvent) -> Void = { [weak self] _ in self?.mouseMoved(t) }
        mouseMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved, .leftMouseDragged], handler: handler)
    }

    private func mouseMoved(_ t: ShellTurn) {
        guard turn?.id == t.id else { return }
        let g = Displays.mouseGlobal()
        let ms = (ProcessInfo.processInfo.systemUptime - t.start) * 1000
        if let last = trail.last, ms - last[2] < 16 { return }  // 60 Hz
        trail.append([g.x - t.display.x, g.y - t.display.y, ms])
        lastMoveT = ms
        overlay.trail(display: t.display.id, points: Array(trail[strokeStart...]))
        pauseWork?.cancel()
        let w = DispatchWorkItem { [weak self] in self?.finalizeStroke(t) }
        pauseWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.32, execute: w)
    }

    private func finalizeStroke(_ t: ShellTurn) {
        guard strokeStart < trail.count else { return }
        let pts = Array(trail[strokeStart...])
        strokeStart = trail.count
        let s = StrokeClassifier.classify(pts.map { [$0[0], $0[1]] })
        guard s.kind != .ignore, s.kind != .point || pts.count > 1 else { return }
        if s.kind == .point && pts.count < 3 { return }
        client.send(TurnStroke(turnId: t.id, points: pts, kind: s.kind.rawValue, bbox: s.bbox))
    }

    private func stopTrail(final: Bool, turn t: ShellTurn) {
        if let m = mouseMonitor { NSEvent.removeMonitor(m); mouseMonitor = nil }
        pauseWork?.cancel()
        if final && t.mode == "talk" { finalizeStroke(t) }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in self?.overlay.clearTrail() }
    }

    // MARK: - brain messages

    func handle(_ m: BrainMessage) {
        switch m {
        case .helloAck(let a): onHelloAck?(a)
        case .status(let s):
            brainState = s.state
            overlay.buddy.view.apply(BuddyCursorView.State(rawValue: s.state) ?? .idle)
            onStatus?(s.state, s.detail)
        case .sttPartial(let p):
            if let t = turn, t.id == p.turnId, t.mode == "dictate" { showNotice(p.text, near: t, autoHide: nil) }
        case .sttFinal(let f):
            if f.text.isEmpty { overlay.bubble.hide() }
        case .assistantSentence(let s): overlay.sentence(turn: s.turnId, idx: s.idx, text: s.text)
        case .sentenceStart(let s): overlay.sentenceStart(turn: s.turnId, idx: s.idx)
        case .speechDone(let d): overlay.speechDone(turn: d.turnId)
        case .overlayPoint(let p): overlay.point(p)
        case .overlayDraw(let d): overlay.draw(d)
        case .overlayClear(let c): overlay.clear(turn: c.turnId)
        case .cardShow(let c): overlay.card(c)
        case .sceneShow(let s): overlay.showScene(s)
        case .sceneFocus(let f): overlay.focusScene(f)
        case .insertText(let i): insert(i)
        case .error(let e):
            if e.code == "secure_field" { overlay.bubble.show(e.message, nearGlobal: Displays.mouseGlobal(), autoHide: 2) }
            else { showError(e.message) }
        case .permissionRequest(let r): showPrompt(r)
        case .permissionDismiss(let r): prompts.removeValue(forKey: r.requestId)?.orderOut(nil)
        case .captureRequest(let r): captureForAgent(r)
        case .driveAction(let a): drive.perform(a, axRefs: lastAXRefs)
        case .driveSession(let s): drive.setActive(s.active)
        case .jobUpdate(let u): overlay.job(u)
        case .homeURL(let h): homeURL = URL(string: h.url)
        case .speak: break
        case .settingsUpdate(let s): applySettings(s.values)
        case .unknown(let t): NSLog("Sidekick: unknown brain message \(t)")
        }
    }

    private func insert(_ i: InsertText) {
        let target = focusedByTurn[i.turnId]
        let multiLine = i.text.contains("\n")
        let r = TextInserter.insert(i.text, into: target?.element, allowAX: !multiLine)
        if i.purpose == "dictation" {
            overlay.bubble.hide()
            client.send(DictationInserted(turnId: i.turnId, text: i.text, method: r.method, elementRef: "pid:\(target?.pid ?? 0)"))
            if r.ok {
                let el = target?.element
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
                    self?.editWatcher.watch(element: el, inserted: i.text, start: r.start) { inserted, now in
                        self?.client.send(DictationEditObserved(turnId: i.turnId, inserted: inserted, now: now))
                    }
                }
            }
        } else {
            client.send(InsertResult(turnId: i.turnId, ok: r.ok, method: r.method, error: r.error))
        }
    }

    private func captureForAgent(_ r: CaptureRequest) {
        let display = Displays.displayUnderMouse() ?? Displays.geometry().first!
        let front = NSWorkspace.shared.frontmostApplication
        let pid = front?.processIdentifier ?? 0
        axQueue.async { [weak self] in
            let (els, refs) = AXSnapshot.capture(pid: pid, display: display, budget: 0.3)
            Task {
                var full: ScreenImage?
                var err: String?
                if r.wantImage ?? true {
                    do {
                        let shot = try await ScreenCapture.capture(displayId: display.id)
                        full = ScreenImage(jpegB64: shot.jpeg.base64EncodedString(), wPx: shot.wPx, hPx: shot.hPx)
                    } catch { err = "screen capture failed" }
                }
                let msg = CaptureResult(requestId: r.requestId,
                                        display: TurnDisplay(id: display.id, sizePt: [display.width, display.height], scale: display.scale),
                                        full: full, elements: els,
                                        frontmostApp: FrontApp(bundleId: front?.bundleIdentifier ?? "", name: front?.localizedName ?? "", pid: pid),
                                        windowTitle: AX.focusedWindowTitle(pid: pid), error: err)
                DispatchQueue.main.async {
                    self?.lastAXRefs = refs
                    self?.client.send(msg)
                }
            }
        }
    }

    private func showPrompt(_ r: PermissionRequest) {
        let p = PromptPanel(requestId: r.requestId, title: r.title, detail: r.detail, allowAlways: r.allowAlways)
        p.onDecision = { [weak self] d in
            self?.client.send(PermissionResponse(requestId: r.requestId, decision: d))
            self?.prompts[r.requestId] = nil
        }
        prompts[r.requestId] = p
        p.present(onDisplay: Displays.displayUnderMouse())
    }

    // MARK: - notices

    private func showNotice(_ text: String, near t: ShellTurn, autoHide: TimeInterval? = 2) {
        var p = Displays.mouseGlobal()
        if let c = t.focused.info.caretRectPt, c.count == 4 {
            p = CGPoint(x: t.display.x + c[0], y: t.display.y + c[1])
        }
        overlay.bubble.show(text, nearGlobal: p, autoHide: autoHide)
    }

    private var errorAction: (() -> Void)?

    func showError(_ message: String, action: (() -> Void)? = nil) {
        overlay.buddy.view.apply(.error)
        let p = Displays.mouseGlobal()
        overlay.bubble.show(message, nearGlobal: CGPoint(x: p.x + 20, y: p.y + 40), autoHide: 4)
        action?()
    }
}
