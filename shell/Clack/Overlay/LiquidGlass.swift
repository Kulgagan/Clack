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

    /// Frost in the middle, 0...1: the edge of the glass stays clear and bends what is behind it, and
    /// the frost fades in from it towards the middle (where the words are), so the lens and the frost
    /// melt into each other instead of reading as a frame around a grey card. With frost, the content
    /// follows the system's light / dark mode instead of flipping with what is behind, so the text
    /// always matches the frost under it. Calls: GlassContent.setFrost.
    var frostStrength: CGFloat = 0 {
        didSet {
            contentView.setFrost(frostStrength, rim: rim, feather: feather)
            contentView.appearance = frostStrength > 0 ? effectiveAppearance : nil
        }
    }

    /// Where the frost starts, in points from the edge (fully clear outside it). Calls: GlassContent.setFrost.
    var rim: CGFloat = 2 { didSet { contentView.setFrost(frostStrength, rim: rim, feather: feather) } }

    /// Over how many points the frost fades in from `rim` to full strength. Calls: GlassContent.setFrost.
    var feather: CGFloat = 16 { didSet { contentView.setFrost(frostStrength, rim: rim, feather: feather) } }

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
    private var frostRim: CGFloat = 2
    private var frostFeather: CGFloat = 16

    /// Show (or remove, at 0) the frosted middle: the desktop behind the window, blurred, fading in
    /// from `rim` over `feather` points so the lens edge dissolves into it with no line between.
    /// Calls: NSVisualEffectView. Needs: the strength, where the frost starts and how long it fades.
    func setFrost(_ strength: CGFloat, rim: CGFloat, feather: CGFloat) {
        frostRim = rim
        frostFeather = feather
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

    /// Fade the frost in from the edge. Calls: featheredMask.
    override func layout() {
        super.layout()
        guard let f = frost else { return }
        f.frame = bounds
        f.maskImage = Self.featheredMask(size: bounds.size, start: frostRim, feather: frostFeather, radius: radius)
    }

    /// A mask whose strength rises smoothly with the distance from the edge: nothing up to `start`, full
    /// at `start + feather`, eased (smoothstep) in between. Drawn as rounded rects stepping inward that
    /// all keep the glass's corner radius (capped so a capsule stays a capsule): the full frost in the
    /// middle is itself a rounded card, never square-cornered, and the fade spreads a little wider round
    /// each corner. A short glass whose middle is closer than that just reaches nearly full strength there.
    /// Calls: Core Graphics. Needs: the size, the fade's start and length, the glass's corner radius.
    static func featheredMask(size: NSSize, start: CGFloat, feather: CGFloat, radius: CGFloat) -> NSImage {
        NSImage(size: size, flipped: false) { r in
            guard let ctx = NSGraphicsContext.current?.cgContext else { return true }
            ctx.setBlendMode(.copy)  // each ring replaces the one under it
            let deepest = min(r.width, r.height) / 2 - 0.25
            let steps = max(2, Int((feather * 2).rounded()))  // half-point rings: no visible banding
            for k in 0...steps {
                let t = CGFloat(k) / CGFloat(steps)
                let inset = start + feather * t
                if inset > deepest { break }
                let a = t * t * (3 - 2 * t)
                let ring = r.insetBy(dx: inset, dy: inset)
                let rad = max(0, min(radius, ring.height / 2, ring.width / 2))
                ctx.setFillColor(NSColor(white: 0, alpha: a).cgColor)
                ctx.addPath(CGPath(roundedRect: ring, cornerWidth: rad, cornerHeight: rad, transform: nil))
                ctx.fillPath()
            }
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
