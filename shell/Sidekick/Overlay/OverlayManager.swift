import AppKit
import SidekickCore

/// Owns the per-display overlay panels, the buddy, cards and the 3D panel, and
/// applies the overlay timing rule (BUILD.md 6.4): items with `idx` wait for
/// `speech.sentence_start(idx)`. Highlights fade after 2 s; other shapes stay
/// until 1.5 s after `speech.done` or until the next turn starts.
final class OverlayManager {
    private(set) var panels: [UInt32: OverlayPanel] = [:]
    let buddy = BuddyPanel()
    let bubble = BubblePanel()
    lazy var scenePanel: Scene3DPanel = makeScenePanel()
    private var cards: [String: CardPanel] = [:]
    private var jobs: [String: JobPanel] = [:]

    var onPartClicked: ((String, String) -> Void)?
    var onSceneClosed: ((String) -> Void)?
    var onCardClosed: ((String) -> Void)?
    var onJobControl: ((String, String, String) -> Void)?
    var captionsEnabled = true

    // turn state
    private var turnId: String?
    private var turnDisplay: UInt32 = CGMainDisplayID()
    private var startedIdx = -1
    private var queue: [(idx: Int, run: () -> Void)] = []
    private var captions: [Int: String] = [:]
    private var clearWork: DispatchWorkItem?
    private var turnCards: [String] = []
    private var speechEnded = false

    init() {
        rebuildPanels()
        NotificationCenter.default.addObserver(forName: NSApplication.didChangeScreenParametersNotification, object: nil, queue: .main) { [weak self] _ in
            self?.rebuildPanels()
        }
    }

    func rebuildPanels() {
        var keep: [UInt32: OverlayPanel] = [:]
        for s in NSScreen.screens {
            let id = Displays.id(of: s)
            if let p = panels[id] { p.reposition(to: s); keep[id] = p } else { keep[id] = OverlayPanel(screen: s, displayId: id) }
        }
        for (id, p) in panels where keep[id] == nil { p.close() }
        panels = keep
    }

    private func panel(_ id: UInt32) -> OverlayPanel? { panels[id] ?? panels.values.first }

    // MARK: - turn lifecycle

    func beginTurn(_ id: String, display: UInt32) {
        clearWork?.cancel()
        if turnId != nil { clearDrawings(); buddy.release() }
        turnId = id
        turnDisplay = display
        speechEnded = false
        startedIdx = -1
        queue.removeAll()
        captions.removeAll()
        panels.values.forEach { $0.hideCaption() }
    }

    func sentence(turn: String, idx: Int, text: String) {
        guard turn == turnId else { return }
        captions[idx] = text
    }

    func sentenceStart(turn: String, idx: Int) {
        guard turn == turnId else { return }
        startedIdx = max(startedIdx, idx)
        if captionsEnabled, let text = captions[idx], !text.isEmpty {
            panel(turnDisplay)?.showCaption(text)
        }
        let ready = queue.filter { $0.idx <= startedIdx }
        queue.removeAll { $0.idx <= startedIdx }
        ready.forEach { $0.run() }
    }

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

    private func scheduleClear(after seconds: TimeInterval) {
        clearWork?.cancel()
        let w = DispatchWorkItem { [weak self] in
            guard let self else { return }
            self.panels.values.forEach { $0.hideCaption() }
            self.clearDrawings()
            self.buddy.release()
        }
        clearWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: w)
    }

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

    func point(_ m: OverlayPoint) {
        enqueue(turn: m.turnId, idx: m.idx) { [weak self] in
            guard let self, let g = Displays.map().toGlobal(displayId: m.displayId, x: m.x, y: m.y) else { return }
            self.buddy.fly(toGlobal: CGPoint(x: g.x, y: g.y), label: m.label.isEmpty ? nil : m.label)
        }
    }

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

    func clear(turn: String?) {
        if turn == nil || turn == turnId {
            queue.removeAll()
            clearDrawings()
            panels.values.forEach { $0.hideCaption() }
            buddy.release()
        }
    }

    func clearDrawings() { panels.values.forEach { $0.js("overlay.clear()") } }

    func trail(display: UInt32, points: [[Double]]) {
        guard let p = panel(display) else { return }
        let now = points.last?[2] ?? 0
        let pts = points.suffix(180).map { "[\($0[0]),\($0[1]),\(now - $0[2])]" }.joined(separator: ",")
        p.js("overlay.trail([\(pts)])")
    }

    func clearTrail() { panels.values.forEach { $0.js("overlay.clearTrail()") } }

    // MARK: - 3D

    private func makeScenePanel() -> Scene3DPanel {
        let p = Scene3DPanel()
        p.onPartClicked = { [weak self] sid, pid in self?.onPartClicked?(sid, pid) }
        p.onClosed = { [weak self] sid in self?.onSceneClosed?(sid) }
        return p
    }

    func showScene(_ m: SceneShow) { scenePanel.show(sceneId: m.sceneId, sceneJSON: m.scene.jsonString()) }
    func focusScene(_ m: SceneFocus) { if scenePanel.sceneId == m.sceneId { scenePanel.focus(partId: m.partId) } }

    // MARK: - jobs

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

    static func jsString(_ s: String) -> String { Scene3DPanel.quote(s) }
}
