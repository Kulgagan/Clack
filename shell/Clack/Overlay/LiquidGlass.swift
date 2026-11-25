// LiquidGlass.swift: Apple's Liquid Glass (macOS 26) for Clack's floating bits, with a frosted fallback.
//
// Calls: NSGlassEffectView by name (the build machine has only the macOS 15 SDK, so it is reached at
//     run time; its contentView / cornerRadius / tintColor / style are public in macOS 26), else
//     NSVisualEffectView.
// Needs: nothing.
// Used by: Overlay/Panels.swift (BubblePanel, the dictation bubble by the caret).

import AppKit

/// A glass surface that bends what is behind it, with a content view on top. On macOS 26 this is the
/// system's own Liquid Glass: lensing at the edges, specular highlights, and its content flips between
/// light and dark text with what is behind it; it also follows Reduce Transparency and Increase
/// Contrast by itself. Before macOS 26, a frosted HUD material in its place.
final class LiquidGlassView: NSView {
    /// How the glass reads. `lens`: see-through, bending what is behind it (Clack's dictation bubble);
    /// `clear`: the system's clear glass, more frosted; `regular`: the standard frost.
    enum Style { case regular, clear, lens }

    /// Put things here; it fills the glass. Its appearance follows the glass (light text over dark
    /// content behind, dark text over light), so plain label colours stay readable.
    let contentView = GlassContent()
    private let glass: NSView
    private let native: Bool

    /// Is the system's Liquid Glass available (macOS 26 and later)? Calls: NSClassFromString.
    static var nativeAvailable: Bool { NSClassFromString("NSGlassEffectView") != nil }

    /// The undocumented glass variant that refracts like a lens (seen on macOS 26.6). Guarded: if the
    /// setter is ever gone, `lens` falls back to the public clear style.
    private static let lensVariant = 11

    /// Build the glass. Calls: NSClassFromString, KVC on NSGlassEffectView, NSVisualEffectView.
    /// Needs: the style and the corner radius.
    init(style: Style = .lens, cornerRadius: CGFloat = 18) {
        if let cls = NSClassFromString("NSGlassEffectView") as? NSView.Type {
            let g = cls.init(frame: .zero)
            g.setValue(style == .regular ? 0 : 1, forKey: "style")  // public: 0 regular, 1 clear
            if style == .lens, g.responds(to: Selector(("set_variant:"))) {
                g.setValue(Self.lensVariant, forKey: "_variant")
            }
            g.setValue(cornerRadius, forKey: "cornerRadius")
            glass = g
            native = true
        } else {
            let v = NSVisualEffectView()
            v.material = .hudWindow
            v.blendingMode = .behindWindow
            v.state = .active
            v.wantsLayer = true
            v.layer?.cornerRadius = cornerRadius
            v.layer?.cornerCurve = .continuous
            v.layer?.masksToBounds = true
            glass = v
            native = false
        }
        super.init(frame: .zero)
        wantsLayer = true
        addSubview(glass)
        if native {
            glass.setValue(contentView, forKey: "contentView")
        } else {
            glass.addSubview(contentView)
        }
        self.cornerRadius = cornerRadius
    }

    /// Not used (no nibs). Calls: nothing. Needs: nothing.
    required init?(coder: NSCoder) { fatalError() }

    /// The glass's corner radius (a capsule when it is half the height). Calls: KVC / CALayer.
    var cornerRadius: CGFloat = 18 {
        didSet {
            if native { glass.setValue(cornerRadius, forKey: "cornerRadius") } else { glass.layer?.cornerRadius = cornerRadius }
            contentView.radius = cornerRadius
        }
    }

    /// How much the middle of the glass is dimmed (dark text) or lightened (light text) for reading,
    /// 0...1; the edges keep their lensing either way. Calls: GlassContent.paint.
    var washStrength: CGFloat {
        get { contentView.wash }
        set { contentView.wash = newValue }
    }

    /// Frost in the middle, 0...1: the glass keeps a clear rim that bends what is behind it, while the
    /// middle (where the words are) blurs it so they read over anything. With frost, the content
    /// follows the system's light / dark mode instead of flipping with what is behind, so the text
    /// always matches the frost under it. Calls: GlassContent.setFrost.
    var frostStrength: CGFloat = 0 {
        didSet {
            contentView.setFrost(frostStrength, rim: rim)
            contentView.appearance = frostStrength > 0 ? effectiveAppearance : nil
        }
    }

    /// Width of the clear rim around the frost, in points. Calls: GlassContent.setFrost.
    var rim: CGFloat = 8 { didSet { contentView.setFrost(frostStrength, rim: rim) } }

    /// Lay the glass and its content over the whole view. Calls: nothing.
    override func layout() {
        super.layout()
        glass.frame = bounds
        if !native { contentView.frame = glass.bounds }
    }

    /// The system switched light / dark: keep frosted content in step. Calls: nothing.
    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        if frostStrength > 0 { contentView.appearance = effectiveAppearance }
    }
}

/// The glass's content view: a wash that matches the content's own appearance, which the system glass
/// flips with what is behind it (dark ink wash under light text, paper wash under dark text).
final class GlassContent: NSView {
    var wash: CGFloat = 0 { didSet { paint() } }
    var radius: CGFloat = 18 { didSet { layer?.cornerRadius = radius; needsLayout = true } }
    private var frost: NSVisualEffectView?
    private var frostRim: CGFloat = 8

    /// Show (or remove, at 0) the frosted middle: the desktop behind the window, blurred, faded in
    /// softly from the rim so the lens edge and the frost meet without a line.
    /// Calls: NSVisualEffectView. Needs: the strength and the rim width.
    func setFrost(_ strength: CGFloat, rim: CGFloat) {
        frostRim = rim
        if strength <= 0 { frost?.removeFromSuperview(); frost = nil; return }
        let f = frost ?? {
            let v = NSVisualEffectView()
            v.material = .popover
            v.blendingMode = .behindWindow
            v.state = .active
            addSubview(v, positioned: .below, relativeTo: subviews.first)
            frost = v
            return v
        }()
        f.alphaValue = strength
        needsLayout = true
    }

    /// Keep the frost inside the rim with a feathered edge. Calls: featheredMask.
    override func layout() {
        super.layout()
        guard let f = frost else { return }
        f.frame = bounds
        f.maskImage = Self.featheredMask(size: bounds.size, inset: frostRim, radius: max(0, radius - frostRim * 0.6))
    }

    /// A mask image: opaque inside a rounded rect `inset` from the edges, fading out over the inset.
    /// Calls: NSImage drawing with a shadow (the soft edge). Needs: the size.
    static func featheredMask(size: NSSize, inset: CGFloat, radius: CGFloat) -> NSImage {
        NSImage(size: size, flipped: false) { r in
            let core = r.insetBy(dx: inset, dy: inset)
            guard core.width > 0, core.height > 0 else { return true }
            let sh = NSShadow()
            sh.shadowBlurRadius = inset * 0.9
            sh.shadowColor = .black
            sh.shadowOffset = .zero
            sh.set()
            NSColor.black.setFill()
            NSBezierPath(roundedRect: core, xRadius: min(radius, core.height / 2), yRadius: min(radius, core.height / 2)).fill()
            return true
        }
    }

    /// Layer-backed, continuous corners. Calls: paint. Needs: nothing.
    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.cornerCurve = .continuous
        paint()
    }

    /// Not used (no nibs). Calls: nothing. Needs: nothing.
    required init?(coder: NSCoder) { fatalError() }

    /// The glass flipped this content light / dark (or the system did). Calls: paint.
    override func viewDidChangeEffectiveAppearance() {
        super.viewDidChangeEffectiveAppearance()
        paint()
    }

    /// Wash for the current appearance: warm ink under light text, paper under dark text. Calls: nothing.
    private func paint() {
        let dark = effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua
        let c = dark ? NSColor(srgbRed: 22 / 255, green: 20 / 255, blue: 18 / 255, alpha: wash)
                     : NSColor(srgbRed: 250 / 255, green: 247 / 255, blue: 241 / 255, alpha: wash * 0.9)
        layer?.backgroundColor = c.cgColor
    }
}
