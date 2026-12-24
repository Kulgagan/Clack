// TurnController.swift: the shell's turn logic, between the hotkeys and the brain.
//
// Calls: EventTap / ChordStateMachine (chord events), MicCapture (audio frames), FocusedElement,
//     AXSnapshot, ScreenCapture, ScreenText (OCR for turn.screen_text), Displays, StrokeClassifier (mouse trail -> turn.stroke),
//     BrainClient (send messages and audio), OverlayManager (overlays, bubble, cards, 3D),
//     TextInserter + EditWatcher (insert.text and vocabulary learning), DriveSession (clicks, typing), ScreenReader,
//     QuickActions (action.request: open an app, read the calendar or reminders), DirectActions (direct.request: what macOS can
//     do itself) and its TimerCenter,
//     TextBoxPanel / PromptPanel (Overlay/), Permissions.
// Needs: Microphone, Screen Recording, Accessibility and Input Monitoring permissions; brain
//     messages decoded by Core/Messages.swift; its counterpart is brain/clack_brain/turn.py.
// Used by: App/AppDelegate.swift (creates it and forwards every brain message to handle(_:)).

import AppKit
@preconcurrency import ApplicationServices  // AXUIElement is not marked Sendable
import AVFoundation
import ClackCore

/// Shell-side coordinator: chord events -> capture + messages; brain messages ->
/// overlays, insertion, prompts (BUILD.md 7.1, 15, 17).
final class TurnController {
    let client: BrainClient
    let tap: EventTap
    let mic = MicCapture()
    let overlay: OverlayManager
    let drive: DriveSession
    var homeURL: URL? { didSet { if let u = homeURL { onHomeURL?(u) } } }
    /// The brain said where Home is: once, and again after every restart.
    var onHomeURL: ((URL) -> Void)?
    var onStatus: ((String, String?) -> Void)?
    /// models.progress: the model download and load steps, for the first window (AppDelegate -> StartupStatus).
    var onProgress: ((ModelsProgress) -> Void)?
    var onHelloAck: ((HelloAck) -> Void)?
    var onOpenHome: (() -> Void)?

    /// The shell's view of the open turn: id, mode, display, focused element, start time.
    private struct ShellTurn {
        let id: String
        let mode: String
        let display: DisplayGeometry
        let focused: FocusedElement
        let start: TimeInterval
    }

    private var turn: ShellTurn?
    private var focusedByTurn: [String: FocusedElement] = [:]
    private var focusedOrder: [String] = []  // focusedByTurn's keys, oldest first (rememberFocused)
    private var brainState = "idle"
    private let textBox = TextBoxPanel()
    private var prompts: [String: PromptPanel] = [:]
    private let editWatcher = EditWatcher()
    private let axQueue = DispatchQueue(label: "clack.ax", qos: .userInitiated)
    private var lastAXRefs: [Int: AXUIElement] = [:]
    private let reader = ScreenReader()
    private lazy var quickActions = QuickActions(reader: reader)
    private let timers = MainActor.assumeIsolated { TimerCenter() }
    private lazy var directActions = DirectActions(timers: timers)
    private var homeCombo: (ModifierSet, String) = ([.control, .command], "a")

    // stroke tracking
    private var mouseMonitor: Any?
    private var trail: [[Double]] = []
    private var strokeStart = 0
    private var pauseWork: DispatchWorkItem?

    // hands-free dictation
    private var handsFreeTimer: Timer?
    private var lastVoiceAt = Date()
    private var handsFreeStarted = Date()

    /// Wire mic, event tap, text box, overlay and drive callbacks to this controller.
    /// Calls: DriveSession(overlay:), MicCapture / EventTap / OverlayManager callbacks.
    /// Needs: the BrainClient, EventTap and OverlayManager from AppDelegate.
    init(client: BrainClient, tap: EventTap, overlay: OverlayManager) {
        self.client = client
        self.tap = tap
        self.overlay = overlay
        self.drive = DriveSession(overlay: overlay, reader: reader)
        mic.onFrame = { [weak self] f in self?.client.sendAudio(f) }
        mic.onFailure = { [weak self] in
            guard let self, self.turn != nil else { return }
            self.endTurn(reason: "cancelled")
            self.showError("Clack can't hear anything: the microphone didn't start. Check the input in System Settings, Sound, then try again.")
        }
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
        drive.onKilled = { [weak self] reason in self?.client.send(DriveKilled(reason: reason)) }
        drive.onResult = { [weak self] r in self?.client.send(r) }
        MainActor.assumeIsolated {
            timers.onDone = { [weak self] text in
                self?.overlay.bubble.show(text, nearGlobal: Displays.mouseGlobal(), autoHide: 12)
            }
        }
    }

    // MARK: - chords

    /// Act on a chord event: begin/end talk or dictation, hands-free, typed box, Esc (interrupt,
    /// also kills drive mode). Calls: beginTurn, endTurn, stopHandsFree, openTypedBox,
    /// BrainClient.send(Interrupt), OverlayManager.clear, DriveSession.kill. Needs: nothing else.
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

    /// Watch for the Home hotkey (default Control+Command+A). Calls: TextInserter.keyCode, onOpenHome. Needs: nothing.
    private func keyDown(_ code: UInt16, _ mods: ModifierSet) {
        // Home hotkey (ctrl+cmd+a by default); observed, not consumed
        if mods == homeCombo.0, let ch = TextInserter.keyCode(for: Character(homeCombo.1)), code == ch {
            onOpenHome?()
        }
    }

    /// Apply settings.update: rebind chords and the Home hotkey, captions on/off, red debug dot,
    /// Clack's color (Clack orange if missing or not a hex color).
    /// Calls: EventTap.configure, ModifierSet.parse, BuddyCursorView.setRecordingIndicator,
    /// HexColor, OverlayManager.setAccent.
    /// Needs: values pushed by the brain (brain/clack_brain/server.py SHELL_KEYS).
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
        overlay.setAccent(values["buddy.color"]?.stringValue.flatMap(HexColor.init) ?? .clack)
    }

    // MARK: - turns

    /// New turn context on the display under the mouse (or the given one); nil if there is no display.
    /// Calls: Displays, FocusedElement.capture. Needs: nothing.
    private func newTurnContext(mode: String, display: DisplayGeometry? = nil) -> ShellTurn? {
        guard let display = display ?? Displays.forTurn() else { return nil }
        let focused = FocusedElement.capture(display: display)
        return ShellTurn(id: UUID().uuidString, mode: mode, display: display, focused: focused, start: ProcessInfo.processInfo.systemUptime)
    }

    /// Start the turn's screenshot right away. The Accessibility reads at the start of a turn (focused
    /// element, caret, window title) go to the frontmost app and can take tens of milliseconds, and the
    /// brain's screenshot prefill is what the reply waits for; captureScreen sends the result after
    /// turn.begin. Calls: ScreenCapture.capture. Needs: Screen Recording permission.
    private func startScreenshot(display: DisplayGeometry) -> Task<ScreenCapture.Shot, Error> {
        Task { try await ScreenCapture.capture(displayId: display.id) }
    }

    /// The Mac sleeps, another user is here, or something changed that the brain needs to know (SystemWatcher). Nothing goes on
    /// recording, typing or clicking meanwhile. Calls: endTurn, DriveSession.kill, BrainClient.send(SystemEvent).
    func systemEvent(_ kind: String) {
        if kind == "sleep" || kind == "away" {
            drive.kill(reason: "system")
            if tap.machine.handsFree { tap.stopHandsFree() }
            if turn != nil { endTurn(reason: "cancelled") }
            textBox.orderOut(nil)
            overlay.clear(turn: nil)
        }
        if kind == "wake" || kind == "back" { tap.revive() }
        client.send(SystemEvent(kind: kind))
    }

    /// The brain is gone (it crashed or was restarted). What it was doing is lost, and the user is told so; nothing stays half
    /// pressed or half open. Calls: DriveSession.kill, endTurn, dismissPrompt, showError.
    func disconnected() {
        let lost = drive.active ? "what I was doing" : ["thinking", "speaking"].contains(brainState) ? "my answer" : turn != nil ? "what you were saying" : ""
        drive.kill(reason: "disconnected")
        drive.setActive(false)
        if turn != nil { endTurn(reason: "cancelled") }
        for id in Array(prompts.keys) { dismissPrompt(id)?.orderOut(nil) }
        overlay.clear(turn: nil)
        brainState = "loading"
        if !lost.isEmpty { showError("Clack's engine stopped, and \(lost) was lost. It is starting again: please ask once more in a moment.") }
    }

    /// Start a talk or dictation turn: interrupt any reply, refuse password fields for dictation,
    /// send turn.begin, stream the mic; for talk also start the screenshot, AX snapshot and trail.
    /// Calls: newTurnContext, sendBegin, MicCapture.startStreaming, OverlayManager.beginTurn,
    /// captureScreen, startTrail, showNotice, startHandsFreeTimer. Needs: nothing else.
    private func beginTurn(mode: String, handsFree: Bool = false) {
        if ["speaking", "thinking"].contains(brainState) { client.send(Interrupt(reason: "new_turn")) }
        if let t = turn, t.mode != "type" { endTurn(reason: "cancelled") }
        // Without these a turn recorded silence and ended without a word.
        guard Permissions.mic else { refuse(.mic, handsFree: handsFree); return }
        guard client.connected else {
            showError("Clack is still starting. Try again in a moment.")
            if handsFree { tap.stopHandsFree() }
            return
        }
        guard let display = Displays.forTurn() else { return }
        let shot = mode == "talk" ? startScreenshot(display: display) : nil
        guard let t = newTurnContext(mode: mode, display: display) else { return }
        if mode == "dictate" && t.focused.info.isSecure {
            showNotice("Clack never types into password fields.", near: t)
            if handsFree { tap.stopHandsFree() }
            return
        }
        turn = t
        rememberFocused(t)
        sendBegin(t)
        mic.startStreaming()
        if mode == "talk" {
            overlay.beginTurn(t.id, display: t.display.id)
            captureScreen(for: t, shot: shot)
            startTrail(t)
        } else {
            showNotice(handsFree ? "Listening (hands-free)..." : "Listening...", near: t, autoHide: nil)
            if handsFree { startHandsFreeTimer() }
        }
    }

    /// Say which permission is missing and open its page in System Settings. Calls: showError, Permissions.open.
    private func refuse(_ k: Permissions.Kind, handsFree: Bool) {
        if handsFree { tap.stopHandsFree() }
        if k == .mic, AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined { Permissions.requestMic { _ in }; return }
        showError(k.missing, action: { Permissions.open(k.pane) })
    }

    /// Send turn.begin with the frontmost app, window title, display and focused element. Calls: AX.focusedWindowTitle, BrainClient.send. Needs: nothing.
    private func sendBegin(_ t: ShellTurn) {
        let front = NSWorkspace.shared.frontmostApplication
        let pid = front?.processIdentifier ?? 0
        let title = AX.focusedWindowTitle(pid: pid)
        client.send(TurnBegin(
            turnId: t.id, mode: t.mode,
            frontmostApp: FrontApp(front),
            windowTitle: title,
            display: TurnDisplay(t.display),
            focusedElement: t.focused.info))
    }

    /// Take the AX snapshot (background queue) and the screenshot (async) and send both, then the text
    /// read off the screenshot. `shot` is a screenshot already started (startScreenshot); it is only sent
    /// from here, after turn.begin. Calls: AXSnapshot.capture, ScreenCapture.capture, ScreenText.recognize,
    /// BrainClient.send, showError.
    /// Needs: Accessibility and Screen Recording permission.
    private func captureScreen(for t: ShellTurn, shot started: Task<ScreenCapture.Shot, Error>? = nil) {
        let pid = NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0
        axQueue.async { [weak self] in
            let tree = AXSnapshot.capture(pid: pid, display: t.display)
            DispatchQueue.main.async {
                self?.lastAXRefs = tree.refs
                self?.client.send(TurnAXSnapshot(turnId: t.id, elements: tree.elements))
            }
        }
        let client = self.client, reader = self.reader
        let pending = started ?? startScreenshot(display: t.display)
        Task { [weak self] in
            do {
                let shot = try await pending.value
                let msg = TurnScreenshot(turnId: t.id, full: shot.message)
                client.send(msg)
                // then the text on it, so points can land on the words of diagrams and PDFs
                let image = shot.cgImage, w = t.display.width, h = t.display.height
                let items = await Task.detached(priority: .utility) {
                    ScreenText.recognize(image, displayWidth: w, displayHeight: h)
                }.value
                client.send(TurnScreenText(turnId: t.id, items: items))
                // The act loop's first look, taken now while the user is still talking: if this turns out to be
                // something to do, only what changed since is read then (about 50 ms instead of 300 to 500).
                _ = await reader.lines(on: t.display)
            } catch {
                Task { @MainActor in
                    if Permissions.screen {  // allowed, and still no picture: the turn goes on without one
                        NSLog("Clack: screen capture failed: \((error as NSError).domain) \((error as NSError).code)")
                    } else {
                        self?.showError(Permissions.Kind.screen.missing, action: { Permissions.open(.screen) })
                    }
                }
            }
        }
    }

    /// End the turn: the buddy's little wiggle and sparks when the keys were let go (talk, dictation,
    /// stopping hands-free; not a cancelled chord), then stop the mic and trail, send turn.end and update
    /// the dictation bubble. Calls: BuddyCursorView.celebrate, MicCapture, stopTrail, BrainClient.send.
    /// Needs: nothing.
    private func endTurn(reason: String) {
        guard let t = turn else { return }
        turn = nil
        if reason == "released" { overlay.buddy.view.celebrate() }
        mic.stopStreaming()
        mic.disarm()
        stopTrail(final: true, turn: t)
        handsFreeTimer?.invalidate()
        client.send(TurnEnd(turnId: t.id, reason: reason))
        if t.mode == "dictate" {
            if reason == "cancelled" { overlay.bubble.hide() } else { showNotice("Transcribing...", near: t, autoHide: 8) }
        }
    }

    /// Stop hands-free dictation. Calls: EventTap.stopHandsFree, endTurn. Needs: nothing.
    private func stopHandsFree() {
        tap.stopHandsFree()
        endTurn(reason: "released")
    }

    /// Auto-stop hands-free after 60 s of silence or 10 minutes. Calls: Timer, stopHandsFree. Needs: MicCapture levels.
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

    /// Double-tap Control: start a typed turn (screenshot taken now) and show the text box. Calls: newTurnContext, sendBegin, captureScreen, TextBoxPanel.present. Needs: nothing.
    private func openTypedBox() {
        guard let display = Displays.forTurn() else { return }
        let shot = startScreenshot(display: display)
        guard let t = newTurnContext(mode: "type", display: display) else { return }
        turn = t
        rememberFocused(t)
        sendBegin(t)
        overlay.beginTurn(t.id, display: t.display.id)
        captureScreen(for: t, shot: shot)
        textBox.present(onDisplay: t.display)
    }

    /// Send the typed text and end the turn as submitted. Calls: BrainClient.send(TurnText, TurnEnd). Needs: an open typed turn.
    private func submitTyped(_ text: String) {
        guard let t = turn, t.mode == "type" else { return }
        client.send(TurnText(turnId: t.id, text: text))
        turn = nil
        client.send(TurnEnd(turnId: t.id, reason: "submitted"))
    }

    /// A 3D part was clicked: start a part_click turn. Calls: newTurnContext, sendBegin, BrainClient.send(PartClicked). Needs: nothing.
    private func partClicked(sceneId: String, partId: String) {
        guard let t = newTurnContext(mode: "part_click") else { return }
        rememberFocused(t)
        sendBegin(t)
        overlay.beginTurn(t.id, display: t.display.id)
        client.send(PartClicked(turnId: t.id, sceneId: sceneId, partId: partId))
    }

    /// Remember the element focused when turn t began (drafts are inserted there), keeping the last 30 turns.
    /// Only the oldest go: clearing the whole cache past 30 used to drop the turn just added too.
    /// Calls: nothing. Needs: nothing.
    private func rememberFocused(_ t: ShellTurn) {
        focusedByTurn[t.id] = t.focused
        focusedOrder.append(t.id)
        while focusedOrder.count > 30 { focusedByTurn.removeValue(forKey: focusedOrder.removeFirst()) }
    }

    // MARK: - stroke trail (BUILD.md 12)

    /// Start recording the mouse trail for this talk turn. Calls: NSEvent.addGlobalMonitorForEvents. Needs: nothing.
    private func startTrail(_ t: ShellTurn) {
        trail.removeAll()
        strokeStart = 0
        let handler: (NSEvent) -> Void = { [weak self] _ in self?.mouseMoved(t) }
        mouseMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.mouseMoved, .leftMouseDragged], handler: handler)
    }

    /// Record a trail point (60 Hz), redraw the trail, finalize the stroke after a 0.32 s pause. Calls: Displays.mouseGlobal, OverlayManager.trail, finalizeStroke. Needs: nothing.
    private func mouseMoved(_ t: ShellTurn) {
        guard turn?.id == t.id else { return }
        let g = Displays.mouseGlobal()
        let ms = (ProcessInfo.processInfo.systemUptime - t.start) * 1000
        if let last = trail.last, ms - last[2] < 16 { return }  // 60 Hz
        trail.append([g.x - t.display.x, g.y - t.display.y, ms])
        overlay.trail(display: t.display.id, points: Array(trail[strokeStart...]))
        pauseWork?.cancel()
        let w = DispatchWorkItem { [weak self] in self?.finalizeStroke(t) }
        pauseWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.32, execute: w)
    }

    /// Classify the latest stroke and send turn.stroke if it is a point/circle/scribble. Calls: StrokeClassifier.classify, BrainClient.send. Needs: nothing.
    private func finalizeStroke(_ t: ShellTurn) {
        guard strokeStart < trail.count else { return }
        let pts = Array(trail[strokeStart...])
        strokeStart = trail.count
        let s = StrokeClassifier.classify(pts.map { [$0[0], $0[1]] })
        guard s.kind != .ignore, s.kind != .point || pts.count > 1 else { return }
        if s.kind == .point && pts.count < 3 { return }
        client.send(TurnStroke(turnId: t.id, points: pts, kind: s.kind.rawValue, bbox: s.bbox))
    }

    /// Stop tracking; finalize the last stroke; clear the trail after 2 s. Calls: NSEvent.removeMonitor, finalizeStroke, OverlayManager.clearTrail. Needs: nothing.
    private func stopTrail(final: Bool, turn t: ShellTurn) {
        if let m = mouseMonitor { NSEvent.removeMonitor(m); mouseMonitor = nil }
        pauseWork?.cancel()
        if final && t.mode == "talk" { finalizeStroke(t) }
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in self?.overlay.clearTrail() }
    }

    // MARK: - brain messages

    /// Route one brain message: status to the buddy/menu, transcripts to the bubble, sentences and
    /// overlays to OverlayManager, insert.text, errors, permission prompts, things to do on the Mac,
    /// home URL, settings. Calls: OverlayManager.*, insert, showPrompt, quickActions, ScreenReader,
    /// DriveSession.perform / setActive, applySettings. Needs: messages from BrainClient.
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
        case .sentenceStart(let s): overlay.sentenceStart(turn: s.turnId, idx: s.idx, wordMs: s.wordMs, durationMs: s.durationMs)
        case .speechDone(let d): overlay.speechDone(turn: d.turnId)
        case .overlayPoint(let p): overlay.point(p)
        case .overlayDraw(let d): overlay.draw(d)
        case .overlayClear(let c): overlay.clear(turn: c.turnId)
        case .cardShow(let c): overlay.card(c)
        case .sceneShow(let s): overlay.showScene(s)
        case .sceneFocus(let f): overlay.focusScene(f)
        case .diagramShow(let d): overlay.diagram(d)
        case .diagramFocus(let f): overlay.focusDiagram(f)
        case .insertText(let i): insert(i)
        case .error(let e):
            if e.code == "secure_field" { overlay.bubble.show(e.message, nearGlobal: Displays.mouseGlobal(), autoHide: 2) }
            else { showError(e.message) }
        case .permissionRequest(let r): showPrompt(r)
        case .permissionDismiss(let r): dismissPrompt(r.requestId)?.orderOut(nil)
        case .driveAction(let a): drive.perform(a, axRefs: lastAXRefs)
        case .driveSession(let s): drive.setActive(s.active)
        case .homeURL(let h): homeURL = URL(string: h.url)
        case .speak: break
        case .settingsUpdate(let s): applySettings(s.values)
        case .modelsProgress(let p): onProgress?(p)
        case .actionRequest(let r):
            let client = self.client, actions = quickActions, reader = self.reader
            Task {
                let look = r.kind == "controls" ? await reader.look(r) : await actions.perform(r)
                await MainActor.run { [weak self] in
                    if !look.refs.isEmpty { self?.lastAXRefs = look.refs }  // the ids drive.action presses
                    client.send(look.result)
                }
            }
        case .directRequest(let r):
            let client = self.client, actions = directActions
            Task { client.send(await actions.perform(r)) }
        case .unknown(let t): NSLog("Clack: unknown brain message \(t)")
        }
    }

    /// insert.text: insert into the element focused at turn start; after dictation watch the field for
    /// corrections, after a draft report the result. Calls: TextInserter.insert, BrainClient.send(InsertResult /
    /// DictationEditObserved), EditWatcher.watch. Needs: Accessibility permission.
    private func insert(_ i: InsertText) {
        let target = focusedByTurn[i.turnId]
        let multiLine = i.text.contains("\n")
        let r = TextInserter.insert(i.text, into: target?.element, allowAX: !multiLine)
        if i.purpose == "dictation" {
            overlay.bubble.hide()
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

    /// Forget a prompt; with none left, moving the mouse is the brake again. Calls: DriveSession.paused.
    @discardableResult
    private func dismissPrompt(_ id: String) -> PromptPanel? {
        let p = prompts.removeValue(forKey: id)
        drive.paused = !prompts.isEmpty
        return p
    }

    /// Ask before something that cannot be undone, and send the decision. Calls: PromptPanel, BrainClient.send(PermissionResponse). Needs: nothing.
    private func showPrompt(_ r: PermissionRequest) {
        let p = PromptPanel(requestId: r.requestId, title: r.title, detail: r.detail, allowAlways: r.allowAlways)
        p.onDecision = { [weak self] d in
            self?.dismissPrompt(r.requestId)
            self?.client.send(PermissionResponse(requestId: r.requestId, decision: d))
        }
        prompts[r.requestId] = p
        drive.paused = true  // reaching for the button is not taking over
        p.present(onDisplay: Displays.displayUnderMouse())
    }

    // MARK: - notices

    /// Show a bubble near the caret (or the mouse). Calls: BubblePanel.show. Needs: nothing.
    private func showNotice(_ text: String, near t: ShellTurn, autoHide: TimeInterval? = 2) {
        var p = Displays.mouseGlobal()
        if let c = t.focused.info.caretRectPt, c.count == 4 {
            p = CGPoint(x: t.display.x + c[0], y: t.display.y + c[1])
        }
        overlay.bubble.show(text, nearGlobal: p, autoHide: autoHide)
    }

    /// Blink the buddy red and show the error near the mouse; run an optional fix-it action. Calls: BuddyCursorView.apply, BubblePanel.show. Needs: nothing.
    func showError(_ message: String, action: (() -> Void)? = nil) {
        overlay.buddy.view.apply(.error)
        let p = Displays.mouseGlobal()
        overlay.bubble.show(message, nearGlobal: CGPoint(x: p.x + 20, y: p.y + 40), autoHide: BubblePlace.seconds(toRead: message), whole: true)
        action?()
    }
}
