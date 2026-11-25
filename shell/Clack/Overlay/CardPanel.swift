// CardPanel.swift: a note card next to what Clack is talking about (card.show).
//
// Calls: AppKit (NSTextField, NSTrackingArea), NonActivatingPanel.hudBackground, Displays.primaryHeight.
// Needs: card text from the brain, routed through Overlay/OverlayManager.swift.
// Used by: Overlay/OverlayManager.swift (card).

import AppKit
import ClackCore

// MARK: - Cards (BUILD.md 13.5)

/// Card (card.show): title + body with **bold** and `code`, auto-dismiss unless hovered.
/// Calls: NSVisualEffectView, NSTrackingArea. Needs: card text from the brain.
final class CardPanel: NonActivatingPanel {
    let cardId: String
    var onClose: ((String) -> Void)?
    private var dismissWork: DispatchWorkItem?
    private var hovering = false
    private let titleLabel = NSTextField(labelWithString: "")
    private let bodyLabel = NSTextField(wrappingLabelWithString: "")
    private var tracking: NSTrackingArea?

    /// Build the card UI. Calls: lightMarkdown, layoutContent. Needs: id, title, body.
    init(cardId: String, title: String, body: String) {
        self.cardId = cardId
        super.init(rect: NSRect(x: 0, y: 0, width: 300, height: 120))
        let bg = Self.hudBackground(cornerRadius: 12)
        contentView = bg
        titleLabel.font = NSFont.systemFont(ofSize: 14, weight: .semibold)
        titleLabel.stringValue = title
        bodyLabel.font = NSFont.systemFont(ofSize: 13)
        bodyLabel.attributedStringValue = Self.lightMarkdown(body)
        bodyLabel.maximumNumberOfLines = 0
        bg.addSubview(titleLabel)
        bg.addSubview(bodyLabel)
        layoutContent(width: 300)
    }

    /// Render **bold** and `inline code` only. Calls: NSAttributedString. Needs: nothing.
    static func lightMarkdown(_ s: String) -> NSAttributedString {
        // bold (**x**) and inline code (`x`) only
        let out = NSMutableAttributedString()
        let base: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: 13), .foregroundColor: NSColor.labelColor]
        var i = s.startIndex
        while i < s.endIndex {
            if s[i...].hasPrefix("**"), let end = s[s.index(i, offsetBy: 2)...].range(of: "**") {
                let inner = String(s[s.index(i, offsetBy: 2)..<end.lowerBound])
                out.append(NSAttributedString(string: inner, attributes: base.merging([.font: NSFont.systemFont(ofSize: 13, weight: .bold)]) { $1 }))
                i = end.upperBound
            } else if s[i] == "`", let end = s[s.index(after: i)...].firstIndex(of: "`") {
                let inner = String(s[s.index(after: i)..<end])
                out.append(NSAttributedString(string: inner, attributes: base.merging([.font: NSFont.monospacedSystemFont(ofSize: 12, weight: .regular),
                                                                                       .backgroundColor: NSColor.quaternaryLabelColor]) { $1 }))
                i = s.index(after: end)
            } else {
                out.append(NSAttributedString(string: String(s[i]), attributes: base))
                i = s.index(after: i)
            }
        }
        return out
    }

    /// Size the card to its text and refresh the hover tracking area. Calls: NSTextField.sizeThatFits. Needs: nothing.
    private func layoutContent(width: CGFloat) {
        let pad: CGFloat = 14
        let bodySize = bodyLabel.sizeThatFits(NSSize(width: width - 2 * pad, height: 400))
        let h = pad + 30 + bodySize.height + pad
        setContentSize(NSSize(width: width, height: h))
        titleLabel.frame = NSRect(x: pad, y: h - pad - 22, width: width - 2 * pad - 20, height: 20)
        bodyLabel.frame = NSRect(x: pad, y: pad, width: width - 2 * pad, height: bodySize.height)
        if let t = tracking { contentView?.removeTrackingArea(t) }
        let ta = NSTrackingArea(rect: NSRect(x: 0, y: 0, width: width, height: h), options: [.mouseEnteredAndExited, .activeAlways], owner: self, userInfo: nil)
        contentView?.addTrackingArea(ta)
        tracking = ta
    }

    /// Hovering keeps the card open. Calls: nothing. Needs: nothing.
    override func mouseEntered(with event: NSEvent) { hovering = true; dismissWork?.cancel() }
    /// Leaving restarts a 6 s dismiss. Calls: scheduleDismiss. Needs: nothing.
    override func mouseExited(with event: NSEvent) { hovering = false; scheduleDismiss(after: 6) }

    /// Place beside the anchor (last POINT) or at the display's top-right. Calls: CGDisplayBounds, setFrameOrigin. Needs: the anchor and display.
    func place(nearGlobal anchor: CGPoint?, display: DisplayGeometry?) {
        let primaryH = Displays.primaryHeight
        let size = frame.size
        var gx: CGFloat, gy: CGFloat
        if let a = anchor, let d = display {
            gx = a.x + 40
            if gx + size.width > d.x + d.width - 10 { gx = a.x - size.width - 40 }
            gy = max(d.y + 30, min(a.y - size.height / 2, d.y + d.height - size.height - 20))
        } else if let d = display {
            gx = d.x + d.width - size.width - 24
            gy = d.y + 60
        } else {
            gx = 100; gy = 100
        }
        setFrameOrigin(NSPoint(x: gx, y: primaryH - gy - size.height))
        orderFrontRegardless()
    }

    /// Close after a delay unless hovered. Calls: closeCard. Needs: nothing.
    func scheduleDismiss(after seconds: TimeInterval) {
        dismissWork?.cancel()
        guard !hovering else { return }
        let w = DispatchWorkItem { [weak self] in self?.closeCard() }
        dismissWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds, execute: w)
    }

    /// Hide and report ui.card_closed. Calls: onClose. Needs: nothing.
    func closeCard() {
        orderOut(nil)
        onClose?(cardId)
    }

    /// The close button closes the card. Calls: closeCard. Needs: nothing.
    override func performClose(_ sender: Any?) { closeCard() }
}
