// CaptionView.swift: the live caption of what Clack is saying, bottom centre of the display.
//
// Calls: LiquidGlassView (Overlay/LiquidGlass.swift: Liquid Glass with a lens rim and a frosted middle),
//     CaptionPager (ClackCore: pages and where the voice is), NSWorkspace (Reduce Motion), Core Animation.
// Needs: the sentence text (assistant.sentence) and its timing (speech.sentence_start word_ms /
//     duration_ms, from Kokoro); without timing it paces itself.
// Used by: Overlay/OverlayPanel.swift (showCaption / hideCaption / setAccent).

import AppKit
import ClackCore
import QuartzCore

/// Liquid Glass with Clack's serif voice, like the dictation bubble: a clear rim that bends and mirrors
/// what is behind it, and a frosted middle so the words read over anything. A long sentence is shown
/// in pages of up to two lines that
/// turn when the voice reaches them (never cut off with "..."), and the words of the page brighten as
/// they are said. A small dot in Clack's colour breathes while it speaks. Light or dark with the
/// system. Reduce Motion: pages swap without sliding, the dot holds still and every word is at full
/// strength from the start.
final class CaptionView: NSView {
    private let glass = LiquidGlassView(style: .lens, cornerRadius: CaptionView.radius)
    private let dotView = NSView(frame: NSRect(x: 0, y: 0, width: 7, height: 7))  // Clack's colour
    private var dot: CALayer { dotView.layer! }
    private let label = NSTextField(wrappingLabelWithString: "")

    private var words: [String] = []
    private var marks: [Int] = []
    private var pages: [Range<Int>] = []
    private var started: CFTimeInterval = 0
    private var timer: Timer?
    private var shownPage = -1
    private var shownSpoken = -1
    private var accent = NSColor(srgbRed: 1, green: 90 / 255, blue: 54 / 255, alpha: 1)
    private var reduceMotion = false
    private var textWidth: CGFloat = 0   // the sentence's widest page; the glass keeps this size

    static let font: NSFont = {
        let base = NSFont.systemFont(ofSize: 20, weight: .regular)
        return base.fontDescriptor.withDesign(.serif).flatMap { NSFont(descriptor: $0, size: 20) } ?? base
    }()
    static let maxTextWidth: CGFloat = 640  // about 60 characters: an easy line to read at a glance
    static let radius: CGFloat = 18
    static let padLeft: CGFloat = 42, padRight: CGFloat = 24, padV: CGFloat = 14
    static let frost: CGFloat = 0.85  // as the dictation bubble: readable words, a rim that still bends
    static let lensFade: CGFloat = 14  // the frost fades in over this many points from the edge (bubble: 9)

    /// Build the glass, dot and label. Calls: LiquidGlassView. Needs: nothing.
    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.masksToBounds = false
        if !LiquidGlassView.nativeAvailable {  // the system glass draws its own depth; the fallback needs one
            layer?.shadowColor = NSColor.black.cgColor
            layer?.shadowOpacity = 0.16
            layer?.shadowRadius = 22
            layer?.shadowOffset = CGSize(width: 0, height: -8)
        }

        glass.rim = 1
        glass.feather = Self.lensFade
        glass.frostStrength = Self.frost
        addSubview(glass)

        dotView.wantsLayer = true
        dot.cornerRadius = 3.5
        dot.shadowOpacity = 0.7
        dot.shadowRadius = 4
        dot.shadowOffset = .zero
        dot.masksToBounds = false
        glass.contentView.addSubview(dotView)

        label.font = Self.font
        label.alignment = .left
        label.maximumNumberOfLines = 0
        label.lineBreakMode = .byWordWrapping
        label.isSelectable = false
        label.wantsLayer = true
        glass.contentView.addSubview(label)
        paint()
    }

    /// Not used (no nibs). Calls: nothing. Needs: nothing.
    required init?(coder: NSCoder) { fatalError() }

    /// Show a sentence: page it, size the glass to its widest page, start following the voice.
    /// Calls: CaptionPager, layoutBox, render, tick. Needs: the overlay's bounds (top-left origin) and
    ///     how far up from the bottom edge to sit (above the Dock).
    func show(text: String, wordMs: [Int]?, durationMs: Int?, in bounds: NSRect, bottomInset: CGFloat) {
        let ws = text.split(whereSeparator: { $0.isWhitespace }).map(String.init)
        guard !ws.isEmpty else { return }
        reduceMotion = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        words = ws
        marks = (wordMs?.count == ws.count) ? wordMs! : CaptionPager.estimatedMarks(words: ws, durationMs: durationMs)
        let maxW = min(Self.maxTextWidth, bounds.width - 160)
        let attrs: [NSAttributedString.Key: Any] = [.font: Self.font]
        let space = (" " as NSString).size(withAttributes: attrs).width
        pages = CaptionPager.pages(words: ws, maxWidth: Double(maxW - 8), space: Double(space),
                                   measure: { Double(($0 as NSString).size(withAttributes: attrs).width) })
        // the glass keeps one size for the whole sentence, the size of its biggest page
        var textW: CGFloat = 0, textH: CGFloat = 0
        for p in pages {
            label.attributedStringValue = attributed(p, spoken: p.upperBound)
            let s = label.sizeThatFits(NSSize(width: maxW, height: 400))
            textW = max(textW, ceil(s.width)); textH = max(textH, ceil(s.height))
        }
        layoutBox(textSize: NSSize(width: textW, height: textH), in: bounds, bottomInset: bottomInset)
        started = CACurrentMediaTime()
        shownPage = -1; shownSpoken = -1
        tick()
        timer?.invalidate()
        let t = Timer(timeInterval: 1.0 / 30, repeats: true) { [weak self] _ in self?.tick() }
        RunLoop.main.add(t, forMode: .common)
        timer = t
        breathe(true)
    }

    /// Fade out and stop following the voice. Calls: NSAnimationContext. Needs: nothing.
    func fadeOut() {
        timer?.invalidate(); timer = nil
        breathe(false)
        NSAnimationContext.runAnimationGroup({ $0.duration = 0.25; animator().alphaValue = 0 }) { [weak self] in
            if self?.alphaValue == 0 { self?.isHidden = true }
        }
    }

    /// Clack's colour for the dot (settings buddy.color). Calls: nothing. Needs: nothing.
    func setAccent(_ c: NSColor) {
        accent = c
        dot.backgroundColor = c.cgColor
        dot.shadowColor = c.cgColor
    }

    /// The system switched light / dark. Calls: paint, render. Needs: nothing.
    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        paint()
        if shownPage >= 0 { render(page: shownPage, spoken: shownSpoken, turn: false) }
    }

    // MARK: - drawing

    private var dark: Bool { effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua }
    private var ink: NSColor { dark ? NSColor(srgbRed: 250 / 255, green: 247 / 255, blue: 241 / 255, alpha: 1)
                                    : NSColor(srgbRed: 17 / 255, green: 17 / 255, blue: 17 / 255, alpha: 1) }

    /// The dot in Clack's colour (the glass handles light and dark itself). Calls: nothing.
    private func paint() {
        CATransaction.begin(); CATransaction.setDisableActions(true)
        dot.backgroundColor = accent.cgColor
        dot.shadowColor = accent.cgColor
        CATransaction.commit()
    }

    /// The page's words: those said in full ink, the rest waiting at a third. Calls: NSAttributedString.
    private func attributed(_ page: Range<Int>, spoken: Int) -> NSAttributedString {
        let para = NSMutableParagraphStyle()
        para.lineHeightMultiple = 1.12
        para.lineBreakMode = .byWordWrapping
        let out = NSMutableAttributedString()
        for i in page {
            let said = reduceMotion || i < spoken
            let color = said ? ink : ink.withAlphaComponent(dark ? 0.52 : 0.42)  // waiting words: dimmer, still readable on frost
            out.append(NSAttributedString(string: (i > page.lowerBound ? " " : "") + words[i],
                                          attributes: [.font: Self.font, .foregroundColor: color, .paragraphStyle: para]))
        }
        return out
    }

    /// Size and place the glass bottom centre, gliding to a new size between sentences.
    /// Calls: NSAnimationContext. Needs: the text size, the overlay's bounds and the bottom inset.
    private func layoutBox(textSize: NSSize, in bounds: NSRect, bottomInset: CGFloat) {
        let w = textSize.width + Self.padLeft + Self.padRight
        let h = textSize.height + 2 * Self.padV
        let target = NSRect(x: ((bounds.width - w) / 2).rounded(), y: (bounds.height - h - bottomInset).rounded(), width: w, height: h)
        let appearing = isHidden || alphaValue < 1
        if appearing {
            isHidden = false
            frame = reduceMotion ? target : target.offsetBy(dx: 0, dy: 8)
            alphaValue = 0
        }
        if !LiquidGlassView.nativeAvailable {
            CATransaction.begin(); CATransaction.setDisableActions(true)
            let inner = CGRect(origin: .zero, size: target.size)
            layer?.shadowPath = CGPath(roundedRect: inner, cornerWidth: Self.radius, cornerHeight: Self.radius, transform: nil)
            CATransaction.commit()
        }
        NSAnimationContext.runAnimationGroup { ctx in
            ctx.duration = appearing ? 0.22 : (reduceMotion ? 0 : 0.18)
            ctx.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.8, 0.2, 1)
            animator().frame = target
            animator().alphaValue = 1
        }
        glass.frame = NSRect(origin: .zero, size: target.size)
        glass.autoresizingMask = [.width, .height]
        textWidth = textSize.width
    }

    /// Centre the page's text in the glass (a one-line page in a two-line glass sits in the middle)
    /// and put the dot on its first line. Calls: NSTextField.sizeThatFits. Needs: layoutBox first.
    private func placeText() {
        let h = glass.bounds.height
        let size = label.sizeThatFits(NSSize(width: textWidth + 4, height: 400))
        let textH = min(ceil(size.height), h - 2 * Self.padV)
        label.frame = NSRect(x: Self.padLeft, y: ((h - textH) / 2).rounded(), width: textWidth + 4, height: textH)
        let lineH = Self.font.ascender - Self.font.descender
        // on the x-height of the first line
        dotView.frame = NSRect(x: 23 - 3.5, y: (label.frame.maxY - lineH * 0.56 - 3.5).rounded(), width: 7, height: 7)
    }

    /// Follow the voice: turn the page or light the next word when the time comes. Calls:
    /// CaptionPager.position, render. Needs: marks and pages from show.
    private func tick() {
        let ms = Int((CACurrentMediaTime() - started) * 1000)
        let pos = CaptionPager.position(at: ms, marks: marks, pages: pages)
        guard pos.page != shownPage || pos.spoken != shownSpoken else { return }
        let turned = pos.page != shownPage
        render(page: pos.page, spoken: pos.spoken, turn: turned && shownPage >= 0)
        shownPage = pos.page; shownSpoken = pos.spoken
        if pos.spoken >= words.count { timer?.invalidate(); timer = nil }  // all said: nothing left to follow
    }

    /// Draw page `page` with `spoken` words said; a new page rises in, unless Reduce Motion is on.
    /// Calls: attributed, CABasicAnimation. Needs: nothing.
    private func render(page: Int, spoken: Int, turn: Bool) {
        guard page < pages.count else { return }
        label.attributedStringValue = attributed(pages[page], spoken: spoken)
        if page != shownPage || !turn { placeText() }
        guard turn, !reduceMotion, let l = label.layer else { return }
        let rise = CABasicAnimation(keyPath: "transform.translation.y")
        rise.fromValue = -6; rise.toValue = 0
        let fade = CABasicAnimation(keyPath: "opacity")
        fade.fromValue = 0; fade.toValue = 1
        let g = CAAnimationGroup()
        g.animations = [rise, fade]
        g.duration = 0.2
        g.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.8, 0.2, 1)
        l.add(g, forKey: "turn")
    }

    /// The dot breathes while Clack speaks (holds still under Reduce Motion). Calls: CABasicAnimation.
    private func breathe(_ on: Bool) {
        dot.removeAnimation(forKey: "breathe")
        guard on, !reduceMotion else { dot.opacity = 0.9; return }
        let a = CABasicAnimation(keyPath: "opacity")
        a.fromValue = 0.45; a.toValue = 1
        let s = CABasicAnimation(keyPath: "transform.scale")
        s.fromValue = 0.8; s.toValue = 1
        let g = CAAnimationGroup()
        g.animations = [a, s]
        g.duration = 0.9; g.autoreverses = true; g.repeatCount = .infinity
        g.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
        dot.add(g, forKey: "breathe")
    }
}
