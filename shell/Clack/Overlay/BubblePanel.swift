// BubblePanel.swift: the Liquid Glass bubble by the caret (dictation's live words and short notices).
//
// Calls: LiquidGlassView (Overlay/LiquidGlass.swift), NSAnimationContext, Displays.primaryHeight.
// Needs: nothing.
// Used by: Overlay/OverlayManager.swift (owns it), App/TurnController.swift (notices, live transcript, errors).

import AppKit

// MARK: - Bubble (live transcript, short notices)

/// The bubble by the caret (dictation's live words, "Listening...", "Transcribing...", short notices):
/// Liquid Glass whose clear edge bends and mirrors what is behind it, melting into a frosted middle so
/// the words read over anything. A capsule for one line, a rounded card when the words wrap (up to three
/// lines, keeping the newest); it glides to its new size as the words come in.
/// Click-through, never takes focus, hidden from Clack's own screenshot (RecordingVisibility for other recorders).
/// Calls: LiquidGlassView (Overlay/LiquidGlass.swift), NSAnimationContext. Needs: nothing.
final class BubblePanel: NSPanel {
    private let glass = LiquidGlassView(style: .lens, cornerRadius: 20)
    private let label = NSTextField(wrappingLabelWithString: "")
    private var hideWork: DispatchWorkItem?
    static let font = NSFont.systemFont(ofSize: 14, weight: .medium)
    static let padX: CGFloat = 16, padY: CGFloat = 10, maxWidth: CGFloat = 380
    static let frost: CGFloat = 0.85  // the middle frosted enough to read over busy text; the rim stays a clear lens

    /// Build the click-through glass bubble. Calls: NSPanel, LiquidGlassView. Needs: nothing.
    init() {
        super.init(contentRect: NSRect(x: 0, y: 0, width: 300, height: 40), styleMask: [.borderless, .nonactivatingPanel],
                   backing: .buffered, defer: false)
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false  // the glass draws its own edge and depth
        level = .screenSaver
        ignoresMouseEvents = true
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        sharingType = RecordingVisibility.sharingType
        glass.rim = 1
        glass.feather = 9  // a thin clear edge that fades into full frost 10 pt in
        glass.frostStrength = Self.frost
        contentView = glass
        label.font = Self.font
        label.textColor = .labelColor  // follows the glass: light over dark content, dark over light
        label.maximumNumberOfLines = 0
        label.lineBreakMode = .byWordWrapping  // wraps; newest() keeps it to three lines
        glass.contentView.addSubview(label)
    }

    /// Never takes focus. Calls: nothing. Needs: nothing.
    override var canBecomeKey: Bool { false }

    /// Show near a global point (caret or mouse), above it when possible; grow or shrink smoothly while
    /// shown. Calls: NSAnimationContext, DispatchQueue (auto-hide). Needs: a global point.
    func show(_ text: String, nearGlobal p: CGPoint, autoHide: TimeInterval? = nil) {
        // wrapped at the bubble's width, three lines at most: live words keep the newest
        let room = Self.maxWidth - 2 * Self.padX
        label.stringValue = Self.newest(text, width: room, lines: 3)
        label.preferredMaxLayoutWidth = room
        let size = label.cell?.cellSize(forBounds: NSRect(x: 0, y: 0, width: room, height: 400)) ?? label.intrinsicContentSize
        let textW = min(room, ceil(size.width)), textH = ceil(size.height)
        let w = min(Self.maxWidth, textW + 2 * Self.padX), h = textH + 2 * Self.padY
        glass.cornerRadius = min(h / 2, 20)  // a capsule for one line
        label.frame = NSRect(x: Self.padX, y: Self.padY, width: w - 2 * Self.padX, height: textH)
        let primaryH = Displays.primaryHeight
        var gy = p.y - h - 10
        if gy < 30 { gy = p.y + 28 }
        let target = NSRect(x: p.x, y: primaryH - gy - h, width: w, height: h)
        let reduce = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        if isVisible && alphaValue > 0 {
            NSAnimationContext.runAnimationGroup { ctx in
                ctx.duration = reduce ? 0 : 0.16
                ctx.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.8, 0.2, 1)
                animator().setFrame(target, display: true)
                animator().alphaValue = 1
            }
        } else {
            setFrame(target, display: true)
            alphaValue = reduce ? 1 : 0
            orderFrontRegardless()
            if !reduce {
                NSAnimationContext.runAnimationGroup { ctx in ctx.duration = 0.18; animator().alphaValue = 1 }
            }
        }
        hideWork?.cancel()
        if let s = autoHide {
            let w = DispatchWorkItem { [weak self] in self?.hide() }
            hideWork = w
            DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: w)
        }
    }

    /// The end of `text` that fits in `lines` wrapped lines, with "…" where older words were dropped
    /// (dictation's live words grow at the end). Calls: NSAttributedString.boundingRect. Needs: nothing.
    static func newest(_ text: String, width: CGFloat, lines: Int) -> String {
        let attrs: [NSAttributedString.Key: Any] = [.font: font]
        let lineH = ceil(font.ascender - font.descender + font.leading)
        let fits = { (s: String) -> Bool in
            NSAttributedString(string: s, attributes: attrs)
                .boundingRect(with: NSSize(width: width, height: 1000), options: [.usesLineFragmentOrigin]).height <= lineH * CGFloat(lines) + 1
        }
        if fits(text) { return text }
        let words = text.split(separator: " ", omittingEmptySubsequences: true).map(String.init)
        var lo = 1, hi = words.count - 1  // how many leading words to drop
        while lo < hi {
            let mid = (lo + hi) / 2
            if fits("…" + words[mid...].joined(separator: " ")) { hi = mid } else { lo = mid + 1 }
        }
        return "…" + words[lo...].joined(separator: " ")
    }

    /// Fade out and hide. Calls: NSAnimationContext, orderOut. Needs: nothing.
    func hide() {
        hideWork?.cancel()
        guard isVisible else { return }
        if NSWorkspace.shared.accessibilityDisplayShouldReduceMotion { orderOut(nil); return }
        NSAnimationContext.runAnimationGroup({ ctx in ctx.duration = 0.16; animator().alphaValue = 0 }) { [weak self] in
            guard let self, self.alphaValue == 0 else { return }
            self.orderOut(nil)
        }
    }
}
