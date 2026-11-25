// OverlayManager.swift: everything the user sees besides menus, synced to speech.
//
// Calls: OverlayPanel (per display; overlay.html JavaScript for drawings and the stroke trail),
//     BuddyPanel, BubblePanel / CardPanel / JobPanel / Scene3DPanel (Overlay/Panels.swift), DiagramPanel,
//     Displays (coordinates), JSONValue.jsonString (scene JSON for the 3D web view).
// Needs: brain messages decoded in Core/Messages.swift (overlay.point / draw / clear,
//     assistant.sentence, speech.sentence_start / done, card.show, scene.*, diagram.*, job.update),
//     and settings buddy.color (setAccent, from TurnController.applySettings).
// Used by: App/AppDelegate.swift (creates it), App/TurnController.swift (forwards messages),
//     Control/DriveSession.swift (buddy).

import AppKit
import ClackCore

/// Owns the per-display overlay panels, the buddy, cards and the 3D panel, and
/// applies the overlay timing rule (BUILD.md 6.4): items with `idx` wait for
/// `speech.sentence_start(idx)`. Highlights fade after 2 s; other shapes stay
/// until 1.5 s after `speech.done` or until the next turn starts.
final class OverlayManager {
    private(set) var panels: [UInt32: OverlayPanel] = [:]
    let buddy = BuddyPanel()
    let bubble = BubblePanel()
    lazy var scenePanel: Scene3DPanel = makeScenePanel()
    private var diagramPanel: DiagramPanel?  // created on the first diagram
    private var cards: [String: CardPanel] = [:]
    private var jobs: [String: JobPanel] = [:]

    var onPartClicked: ((String, String) -> Void)?
    var onSceneClosed: ((String) -> Void)?
    var onCardClosed: ((String) -> Void)?
    var onJobControl: ((String, String, String) -> Void)?
    var captionsEnabled = true
    /// Clack's color (settings buddy.color): the buddy, its glow, and every mark overlay.html draws.
    private(set) var accent = HexColor.clack

    // turn state
    private var turnId: String?
    private var turnDisplay: UInt32 = CGMainDisplayID()
    private var startedIdx = -1
    private var pointedIdx = -1  // sentence of the latest point the buddy went to (stale points are skipped)
    private var queue: [(idx: Int, run: () -> Void)] = []
    private var captions: [Int: String] = [:]
    private var clearWork: DispatchWorkItem?
    private var turnCards: [String] = []
    private var speechEnded = false

    /// Create panels for every display and rebuild them when displays change. Calls: rebuildPanels, NotificationCenter. Needs: nothing.
    init() {
        rebuildPanels()
        NotificationCenter.default.addObserver(forName: NSApplication.didChangeScreenParametersNotification, object: nil, queue: .main) { [weak self] _ in
            self?.rebuildPanels()
        }
    }

    /// Keep one OverlayPanel per current screen (reposition, add, close); new panels draw in the accent.
    /// Calls: Displays.id, OverlayPanel, paintAccent. Needs: nothing.
    func rebuildPanels() {
        var keep: [UInt32: OverlayPanel] = [:]
        for s in NSScreen.screens {
            let id = Displays.id(of: s)
            if let p = panels[id] {
                p.reposition(to: s); keep[id] = p
            } else {
                let p = OverlayPanel(screen: s, displayId: id)
                paintAccent(p)
                keep[id] = p
            }
        }
        for (id, p) in panels where keep[id] == nil { p.close() }
        panels = keep
    }

    /// Recolor Clack: the buddy and its glow, and the circles, arrows, labels and trail on every display.
    /// Calls: BuddyCursorView.setColor, paintAccent. Needs: settings buddy.color.
    func setAccent(_ c: HexColor) {
        guard c != accent else { return }  // settings.update repeats every shell key on each change
        accent = c
        buddy.view.setColor(c)
        panels.values.forEach { paintAccent($0) }
        diagramPanel?.setAccent(c)
    }

    /// Tell one overlay.html the accent (queued until the page has loaded). Calls: OverlayPanel.js. Needs: nothing.
    private func paintAccent(_ p: OverlayPanel) {
        p.js("overlay.setAccent(\(Self.jsString(accent.hex)))")
        p.caption.setAccent(NSColor(srgbRed: accent.red, green: accent.green, blue: accent.blue, alpha: 1))
    }

    /// Panel for a display (or any panel). Calls: nothing. Needs: nothing.
    private func panel(_ id: UInt32) -> OverlayPanel? { panels[id] ?? panels.values.first }

    // MARK: - turn lifecycle

    /// Reset for a new turn: clear old drawings, release the buddy, forget queued items. Calls: clearDrawings, BuddyPanel.release. Needs: the turn id and display.
    func beginTurn(_ id: String, display: UInt32) {
        clearWork?.cancel()
        if turnId != nil { clearDrawings(); buddy.release() }
        turnId = id
        turnDisplay = display
        speechEnded = false
        startedIdx = -1
        pointedIdx = -1
        queue.removeAll()
        captions.removeAll()
        panels.values.forEach { $0.hideCaption() }
    }

    /// Remember sentence idx's caption text (shown when it starts). Calls: nothing. Needs: assistant.sentence.
    func sentence(turn: String, idx: Int, text: String) {
        guard turn == turnId else { return }
        captions[idx] = text
    }

    /// Sentence idx started playing: show its caption (paged and lit in step with the voice) and run
    /// every queued item with idx <= it. Calls: OverlayPanel.showCaption. Needs: speech.sentence_start.
    func sentenceStart(turn: String, idx: Int, wordMs: [Int]? = nil, durationMs: Int? = nil) {
        guard turn == turnId else { return }
        startedIdx = max(startedIdx, idx)
        if captionsEnabled, let text = captions[idx], !text.isEmpty {
            panel(turnDisplay)?.showCaption(text, wordMs: wordMs, durationMs: durationMs)
        }
        let ready = queue.filter { $0.idx <= startedIdx }
        queue.removeAll { $0.idx <= startedIdx }
        ready.forEach { $0.run() }
    }

    /// Reply finished: flush the queue, clear drawings in 1.5 s, cards dismiss in 20 s. Calls: scheduleClear, CardPanel.scheduleDismiss. Needs: speech.done.
    func speechDone(turn: String?) {
        guard turn == nil || turn == turnId else { return }
        // anything still queued (e.g. TTS skipped a sentence) shows now
        let rest = queue
        queue.removeAll()
        rest.forEach { $0.run() }
        speechEnded = true
        scheduleClear(after: 1.5)
        for id in turnCards { cards[id]?.scheduleDismiss(after: 20) }
        turnCards.removeAll()
    }

    /// Hide captions, clear drawings and release the buddy after a delay. Calls: clearDrawings, BuddyPanel.release. Needs: nothing.
    private func scheduleClear(after seconds: TimeInterval) {
        clearWork?.cancel()
        let w = DispatchWorkItem { [weak self] in
            guard let self else { return }
            self.panels.values.forEach { $0.hideCaption() }
            self.clearDrawings()
            self.diagramPanel?.clearFocus()
            self.buddy.release()
        }
        clearWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: w)
    }

    /// Run an item now if its sentence has started (or speech ended), else queue it. Calls: scheduleClear. Needs: nothing.
    private func enqueue(turn: String, idx: Int, _ run: @escaping () -> Void) {
        guard turn == turnId else { return }
        if idx <= startedIdx || speechEnded {
            run()
            // a grounded point can land just after a short reply ended: keep it visible
            if speechEnded { scheduleClear(after: 2.5) }
        } else {
            queue.append((idx, run))
        }
    }

    // MARK: - items

    /// overlay.point: send the buddy to the point (with label) when its sentence starts. In an
    /// explanation the stops come one after another (BuddyPanel.visit holds each for a moment).
    /// A point is skipped if the buddy has already gone to a later sentence's point (its grounding
    /// finished late), so it never points at a part the speech has moved past.
    /// Calls: enqueue, Displays.map().toGlobal, BuddyPanel.visit. Needs: nothing.
    func point(_ m: OverlayPoint) {
        enqueue(turn: m.turnId, idx: m.idx) { [weak self] in
            guard let self, m.idx >= self.pointedIdx,
                  let g = Displays.map().toGlobal(displayId: m.displayId, x: m.x, y: m.y) else { return }
            self.pointedIdx = m.idx
            self.buddy.visit(toGlobal: CGPoint(x: g.x, y: g.y), label: m.label.isEmpty ? nil : m.label)
        }
    }

    /// overlay.draw: call overlay.circle / arrow / highlight / underline / box / badge in overlay.html. Calls: enqueue, OverlayPanel.js. Needs: nothing.
    func draw(_ m: OverlayDraw) {
        enqueue(turn: m.turnId, idx: m.idx) { [weak self] in
            guard let self, let p = self.panel(m.displayId) else { return }
            let s = m.shape
            let label = Self.jsString(m.label ?? "")
            switch s.kind {
            case "circle": p.js("overlay.circle(\(s.x1 ?? 0),\(s.y1 ?? 0),\(s.x2 ?? 0),\(s.y2 ?? 0),\(label))")
            case "arrow": p.js("overlay.arrow(\(s.x ?? 0),\(s.y ?? 0),\(label))")
            case "highlight": p.js("overlay.highlight(\(s.x1 ?? 0),\(s.y1 ?? 0),\(s.x2 ?? 0),\(s.y2 ?? 0))")
            case "underline": p.js("overlay.underline(\(s.x1 ?? 0),\(s.y1 ?? 0),\(s.x2 ?? 0),\(s.y2 ?? 0))")
            case "box": p.js("overlay.box(\(s.x1 ?? 0),\(s.y1 ?? 0),\(s.x2 ?? 0),\(s.y2 ?? 0),\(label))")
            case "badge": p.js("overlay.badge(\(s.x ?? 0),\(s.y ?? 0),\(s.n ?? 1))")
            default: break
            }
        }
    }

    /// card.show: open a CardPanel near the anchor (or top-right) when its sentence starts; replays show at once. Calls: CardPanel, enqueue. Needs: nothing.
    func card(_ m: CardShow) {
        let show = { [weak self] in
            guard let self else { return }
            let c = CardPanel(cardId: m.cardId, title: m.title, body: m.body)
            c.onClose = { [weak self] id in self?.cards[id] = nil; self?.onCardClosed?(id) }
            self.cards[m.cardId] = c
            self.turnCards.append(m.cardId)
            var anchor: CGPoint?
            if let a = m.anchor, let g = Displays.map().toGlobal(displayId: a.displayId, x: a.x, y: a.y) { anchor = CGPoint(x: g.x, y: g.y) }
            c.place(nearGlobal: anchor, display: Displays.map().display(id: m.anchor?.displayId ?? self.turnDisplay))
        }
        if m.turnId == turnId { enqueue(turn: m.turnId, idx: m.idx, show) } else { show(); cards[m.cardId]?.scheduleDismiss(after: 20) }
    }

    /// overlay.clear: drop queued items, drawings, captions; release the buddy. Calls: clearDrawings, BuddyPanel.release. Needs: nothing.
    func clear(turn: String?) {
        if turn == nil || turn == turnId {
            queue.removeAll()
            clearDrawings()
            panels.values.forEach { $0.hideCaption() }
            buddy.release()
        }
    }

    /// Clear drawings on every display. Calls: OverlayPanel.js("overlay.clear()"). Needs: nothing.
    func clearDrawings() { panels.values.forEach { $0.js("overlay.clear()") } }

    /// Draw the fading mouse trail while the talk chord is held (last 180 points). Calls: OverlayPanel.js("overlay.trail(...)"). Needs: [x, y, t_ms] points.
    func trail(display: UInt32, points: [[Double]]) {
        guard let p = panel(display) else { return }
        let now = points.last?[2] ?? 0
        let pts = points.suffix(180).map { "[\($0[0]),\($0[1]),\(now - $0[2])]" }.joined(separator: ",")
        p.js("overlay.trail([\(pts)])")
    }

    /// Remove the trail. Calls: OverlayPanel.js. Needs: nothing.
    func clearTrail() { panels.values.forEach { $0.js("overlay.clearTrail()") } }

    // MARK: - diagrams

    /// diagram.show: open (or redraw) the diagram panel when its sentence starts.
    /// Calls: enqueue, DiagramPanel.show. Needs: nothing.
    func diagram(_ m: DiagramShow) {
        enqueue(turn: m.turnId, idx: m.idx) { [weak self] in
            guard let self else { return }
            let p = self.diagramPanel ?? self.makeDiagramPanel()
            self.diagramPanel = p
            p.show(m, accent: self.accent)
        }
    }

    /// diagram.focus: when its sentence starts, highlight the box and send the buddy to it (an exact
    /// spot: the panel knows where it drew the box). Calls: enqueue, DiagramPanel.focus, BuddyPanel.visit.
    /// Needs: the diagram shown in the panel.
    func focusDiagram(_ m: DiagramFocus) {
        enqueue(turn: m.turnId, idx: m.idx) { [weak self] in
            guard let self, let p = self.diagramPanel, p.diagramId == m.diagramId else { return }
            p.focus(boxId: m.nodeId) { [weak self] tip in
                guard let self, let tip, m.idx >= self.pointedIdx else { return }
                self.pointedIdx = m.idx
                self.buddy.visit(toGlobal: tip, label: nil)
            }
        }
    }

    /// Create the diagram panel and forward box clicks / close (the same messages as 3D parts).
    /// Calls: DiagramPanel. Needs: nothing.
    private func makeDiagramPanel() -> DiagramPanel {
        let p = DiagramPanel()
        p.onBoxClicked = { [weak self] id, box in self?.onPartClicked?(id, box) }
        p.onClosed = { [weak self] id in self?.onSceneClosed?(id) }
        return p
    }

    // MARK: - 3D

    /// Create the 3D panel and forward part clicks / close. Calls: Scene3DPanel. Needs: nothing.
    private func makeScenePanel() -> Scene3DPanel {
        let p = Scene3DPanel()
        p.onPartClicked = { [weak self] sid, pid in self?.onPartClicked?(sid, pid) }
        p.onClosed = { [weak self] sid in self?.onSceneClosed?(sid) }
        return p
    }

    /// scene.show: open the 3D panel with the scene. Calls: Scene3DPanel.show, JSONValue.jsonString. Needs: nothing.
    func showScene(_ m: SceneShow) { scenePanel.show(sceneId: m.sceneId, sceneJSON: m.scene.jsonString()) }
    /// scene.focus: highlight a part in the open scene. Calls: Scene3DPanel.focus. Needs: nothing.
    func focusScene(_ m: SceneFocus) { if scenePanel.sceneId == m.sceneId { scenePanel.focus(partId: m.partId) } }

    // MARK: - jobs

    /// job.update: create or update the job card; finished jobs close after 60 s. Calls: JobPanel. Needs: nothing.
    func job(_ u: JobUpdate) {
        let p = jobs[u.jobId] ?? {
            let j = JobPanel(jobId: u.jobId)
            j.onControl = { [weak self] id, action, text in self?.onJobControl?(id, action, text) }
            jobs[u.jobId] = j
            return j
        }()
        p.update(u)
        if ["done", "failed", "stopped"].contains(u.state) {
            DispatchQueue.main.asyncAfter(deadline: .now() + 60) { [weak self, weak p] in
                if u.state == "done" { p?.orderOut(nil); self?.jobs[u.jobId] = nil }
            }
        }
    }

    /// Quote a string as a JavaScript literal. Calls: Scene3DPanel.quote. Needs: nothing.
    static func jsString(_ s: String) -> String { Scene3DPanel.quote(s) }
}
