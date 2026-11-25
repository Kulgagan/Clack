// DiagramPanel.swift: the floating panel that shows a 2D flowchart (the fast stand-in for 3D models).
//
// Calls: WebPanel (Overlay/NonActivatingPanel.swift) with Resources/web/diagram.html, WebAssets.jsString,
//     JSONValue.jsonString (ClackCore), Displays.primaryHeight (screen point conversion).
// Needs: diagram.show / diagram.focus from the brain (brain/clack_brain/diagram/), already laid out.
// Used by: Overlay/OverlayManager.swift (diagram, focusDiagram, accent), which forwards box clicks
//     (ui.part_clicked, the same message 3D parts use) and closing (ui.scene_closed).

import AppKit
import ClackCore
import WebKit

/// A resizable paper panel at the top right of the screen with the diagram the brain laid out.
/// Clicking a box asks about it; [FOCUS] highlights a box and returns where it is, so the buddy can
/// point at it exactly (no screenshot or grounding involved: we drew it).
/// Calls: WebPanel. Needs: nothing else.
final class DiagramPanel: WebPanel {
    private(set) var diagramId: String?
    var onBoxClicked: ((String, String) -> Void)?
    var onClosed: ((String) -> Void)?

    static let header: CGFloat = 44           // diagram.html's title strip
    static let maxSize = CGSize(width: 760, height: 560)
    static let maxMapSize = CGSize(width: 1040, height: 680)  // process maps hold more: more room before shrinking
    static let minSize = CGSize(width: 380, height: 280)

    /// Load diagram.html. Calls: WebPanel.init. Needs: nothing.
    init() {
        super.init(page: "diagram.html", size: Self.minSize)
        title = "Clack diagram"
        backgroundColor = Brand.paperNS  // paper, before the page paints
        minSize = Self.minSize
    }

    /// Draw a diagram and show the panel, sized to it, at the top right. Calls: call, fit. Needs: diagram.show.
    func show(_ m: DiagramShow, accent: HexColor) {
        diagramId = m.diagramId
        call("window.diagram.setAccent(\(WebAssets.jsString(accent.hex)))")
        call("window.diagram.load(\(m.payload.jsonString()))")
        let size = Self.fit(width: m.width, height: m.height, map: m.shape == "lanes" || m.shape == "flow")
        if !isVisible {
            let f = (NSScreen.main ?? NSScreen.screens[0]).visibleFrame
            setFrame(NSRect(x: f.maxX - size.width - 24, y: f.maxY - size.height - 24, width: size.width, height: size.height), display: true)
            orderFrontRegardless()
        } else {
            // keep the top-right corner where the user left it
            let fr = frame
            setFrame(NSRect(x: fr.maxX - size.width, y: fr.maxY - size.height, width: size.width, height: size.height), display: true, animate: true)
        }
    }

    /// Panel size for a diagram: its own size plus the header, scaled down to fit maxSize. Calls: nothing.
    static func fit(width: Double, height: Double, map: Bool = false) -> CGSize {
        let w = CGFloat(width) + 16, h = CGFloat(height) + header + 8
        let most = map ? maxMapSize : maxSize
        let k = min(1, most.width / w, most.height / h)
        return CGSize(width: max(minSize.width, (w * k).rounded()), height: max(minSize.height, (h * k).rounded()))
    }

    /// Highlight a box and hand back the global point (Quartz, top-left origin) for the buddy's tip: the
    /// box's lower right corner, so the cursor touches the box without covering its words.
    /// Calls: WKWebView.evaluateJavaScript, CGDisplayBounds. Needs: a box id of the shown diagram.
    func focus(boxId: String, done: @escaping (CGPoint?) -> Void) {
        guard ready, isVisible else { done(nil); return }
        web.evaluateJavaScript("window.diagram.focus(\(WebAssets.jsString(boxId)))") { [weak self] result, _ in
            guard let self, let r = result as? [String: Any],
                  let x = r["x"] as? Double, let y = r["y"] as? Double, let w = r["w"] as? Double, let h = r["h"] as? Double else {
                done(nil); return
            }
            // page points are top-left in the content view; the content view fills the window (full-size content).
            // The page says where the tip goes for the box's shape; else the lower right corner.
            let content = self.contentRect(forFrameRect: self.frame)
            let tx = r["tx"] as? Double ?? (x + w - 16), ty = r["ty"] as? Double ?? (y + h - 10)
            let tip = NSPoint(x: content.minX + tx, y: content.maxY - ty)
            let primaryH = Displays.primaryHeight
            done(CGPoint(x: tip.x, y: primaryH - tip.y))
        }
    }

    /// Back to the plain diagram once the reply is over. Calls: call. Needs: nothing.
    func clearFocus() { call("window.diagram.clearFocus()") }

    /// Clack's colour for the focused box. Calls: call. Needs: settings buddy.color.
    func setAccent(_ c: HexColor) { call("window.diagram.setAccent(\(WebAssets.jsString(c.hex)))") }

    /// Messages from diagram.html: box_clicked (asks the brain about the box). Calls: onBoxClicked. Needs: nothing.
    override func received(_ type: String, _ body: [String: Any]) {
        if type == "box_clicked", let box = body["boxId"] as? String, let id = diagramId { onBoxClicked?(id, box) }
    }

    /// Close and report ui.scene_closed (the brain forgets the open diagram). Calls: onClosed. Needs: nothing.
    override func close() {
        super.close()
        if let id = diagramId { onClosed?(id) }
    }
}
