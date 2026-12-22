// BuddyCursorView.swift: draws the buddy cursor and its states with Core Animation.
//
// Calls: CAShapeLayer / CAGradientLayer / CAReplicatorLayer / CATextLayer / CAEmitterLayer,
//     CABasicAnimation / CAKeyframeAnimation / CASpringAnimation, NSWorkspace (Reduce Motion),
//     HexColor and ReleaseWiggle (ClackCore).
// Needs: nothing else.
// Used by: Overlay/BuddyPanel.swift (hosts it), Overlay/OverlayManager.swift and
//     App/TurnController.swift (apply(state) from brain status messages, mic level, labels,
//     red recording dot when debug.save_captures is on, setColor from settings buddy.color,
//     celebrate when the talk or dictation keys are let go).

import AppKit
import ClackCore
import QuartzCore

/// The buddy cursor's look (BUILD.md 13.2): a small pointer in the user's color (settings
/// buddy.color, Clack orange by default) with state visuals (idle, listening, thinking,
/// speaking, error) and a label bubble.
/// Listening and speaking are a glow around the arrow, never a hard-edged shape: listening
/// follows your voice, speaking breathes and radiates on its own. The glow is made from
/// the same color, so changing the color changes the glow with it.
/// Both busy states share one look: three shimmering dots in the arrow's own color, and the arrow's
/// outline becomes the spinner, a bright stroke running round its own edge. Thinking (working out
/// what you said, from the moment you let go) keeps the arrow in your color; loading (models
/// downloading or loading, and the app starting) turns the arrow and its dots a dull grey.
/// The arrow is a piece of tinted glass: its color shows a little of what is behind it, light falls on it from the
/// top left (sheen and a glint near the tip), its far side is deeper, and its rim catches the light.
/// Movement (follow spring, Bezier flights) lives in BuddyPanel. Drawn with Core
/// Animation layers instead of SwiftUI for precise per-frame control.
final class BuddyCursorView: NSView {
    /// Visual states, matching the brain's status values plus offline.
    enum State: String { case idle, listening, thinking, speaking, loading, error, offline }

    /// The arrow's color and the two paler tints its glow is made of. Light reads as light when it
    /// is paler than what is glowing: the aura's core is the color 43% of the way to white, the
    /// speaking pulses 22%.
    private struct Palette {
        let accent, core, wave: NSColor

        /// Calls: NSColor.blended. Needs: an sRGB color.
        init(_ c: HexColor) {
            accent = NSColor(srgbRed: c.red, green: c.green, blue: c.blue, alpha: 1)
            core = accent.blended(withFraction: 0.43, of: .white) ?? accent
            wave = accent.blended(withFraction: 0.22, of: .white) ?? accent
        }
    }

    private var palette = Palette(.clack)

    private let body = CAShapeLayer()
    private let glass = CALayer()              // the light in the glass, inside the arrow's shape (setupGlass)
    private let depth = CAGradientLayer()      // the thick far side: a deeper shade of the color
    private let sheen = CAGradientLayer()      // light across the near face
    private let glint = CAGradientLayer()      // the bright spot by the tip
    private let rim = CAGradientLayer()        // the edge: bright towards the light, faint away from it
    private let rimShape = CAShapeLayer()
    private let dots = CAReplicatorLayer()
    private let dot = CALayer()
    private let glowLayer = CALayer()          // listening/speaking: holds all the light below; fading it fades all of it
    private let bloom = CAShapeLayer()         // wide glow in the arrow's own shape
    private let aura = CAGradientLayer()       // ambient light around the arrow
    private let waves = CAReplicatorLayer()    // speaking only: soft light radiating outward
    private let wave = CAGradientLayer()
    private let traceLayer = CALayer()         // loading: the outline as a spinner (holds the two strokes below)
    private let traceTail = CAShapeLayer()     // a softer stroke trailing the head
    private let traceHead = CAShapeLayer()     // the bright leading stroke
    private let wiggle = CALayer()            // holds the arrow and its light; swings about the tip (celebrate)
    private let sparks = CAEmitterLayer()     // the little burst on release, behind the arrow
    private let labelLayer = CATextLayer()
    private let labelBg = CALayer()
    private let debugDot = CALayer()
    private(set) var state: State = .idle
    /// Thinking or loading: the states that show the dots and the outline spinner.
    private var busy: Bool { state == .thinking || state == .loading }
    private var glow: Glow = .off
    private var voice: CGFloat = 0             // smoothed mic level, 0...1, while listening
    private var reduceMotion = false

    /// Calls: setup. Needs: nothing.
    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.masksToBounds = false
        setup()
    }

    /// Not used (no nibs). Calls: nothing. Needs: nothing.
    required init?(coder: NSCoder) { fatalError() }

    /// Top-left origin. Calls: nothing. Needs: nothing.
    override var isFlipped: Bool { true }

    /// Build the layers: arrow body, glow (bloom, aura, waves), thinking dots, label bubble, debug dot.
    /// Colors come from paint (via apply). Calls: softLight, apply(.idle). Needs: nothing.
    private func setup() {
        guard let root = layer else { return }
        let path = CGMutablePath()  // the arrow pointing up-left, drawn clockwise from the tip (the spinner runs on it)
        path.addLines(between: Self.arrow)
        path.closeSubpath()
        body.path = Self.glassPath
        body.lineJoin = .round
        body.frame = CGRect(x: 0, y: 0, width: 20, height: 20)
        body.shadowColor = NSColor.black.cgColor
        body.shadowOpacity = 0.3
        body.shadowRadius = 2
        body.shadowOffset = CGSize(width: 0, height: -1)

        setupGlass()

        // The glow, with no edge anywhere: the arrow glows along its own outline (body shadow plus
        // a wider bloom in the same shape) over a small warm aura. Speaking adds soft pulses that
        // swell out and dissolve. Every radial layer uses a Gaussian-like falloff; a linear one
        // reads as a disc with a rim.
        bloom.path = path
        bloom.frame = body.frame
        bloom.shadowOffset = .zero
        bloom.shadowRadius = 14
        bloom.shadowOpacity = 1

        let c = Self.glowCentre
        Self.softLight(aura, radius: 28, centre: c)
        Self.softLight(wave, radius: 48, centre: c, profile: Self.wavefront)
        wave.opacity = 0  // only the animation shows it
        waves.addSublayer(wave)
        waves.instanceCount = 2
        waves.instanceDelay = Self.wavePeriod / 2
        // The container's opacity is the on/off switch. The children animate their own opacity
        // (breathing, pulses), and an animation on a property overrides a fade of that same property.
        [waves, aura, bloom].forEach { glowLayer.addSublayer($0) }
        glowLayer.opacity = 0

        // The spinner: two strokes on the arrow's own outline, each a single dash whose pattern is
        // exactly one outline long, so moving the dash phase loops with no seam. The head sits at
        // the front of the tail (its phase is offset by the difference in length).
        for (l, length, width, alpha) in [(traceTail, Self.tailLength, 1.75, 0.45), (traceHead, Self.headLength, 2.0, 1.0)] {
            l.path = path
            l.frame = body.frame
            l.fillColor = nil
            l.strokeColor = NSColor.white.withAlphaComponent(alpha).cgColor
            l.lineWidth = width
            l.lineCap = .round
            l.lineJoin = .round
            l.lineDashPattern = [NSNumber(value: Double(length)), NSNumber(value: Double(Self.perimeter - length))]
            traceLayer.addSublayer(l)
        }
        traceHead.lineDashPhase = Self.perimeter - (Self.tailLength - Self.headLength)
        traceLayer.opacity = 0

        dot.frame = CGRect(x: 22, y: 20, width: 5, height: 5)
        dot.cornerRadius = 2.5
        dots.addSublayer(dot)
        dots.instanceCount = 3
        dots.instanceTransform = CATransform3DMakeTranslation(7, 0, 0)
        dots.instanceDelay = 0.15
        dots.opacity = 0

        labelBg.backgroundColor = NSColor.black.withAlphaComponent(0.78).cgColor
        labelBg.cornerRadius = 8
        labelBg.opacity = 0
        labelLayer.fontSize = 12
        labelLayer.font = NSFont.systemFont(ofSize: 12, weight: .semibold)
        labelLayer.foregroundColor = NSColor.white.cgColor
        labelLayer.contentsScale = NSScreen.main?.backingScaleFactor ?? 2
        labelLayer.alignmentMode = .center
        labelBg.addSublayer(labelLayer)

        debugDot.frame = CGRect(x: 14, y: -4, width: 6, height: 6)
        debugDot.cornerRadius = 3
        debugDot.backgroundColor = NSColor.systemRed.cgColor
        debugDot.isHidden = true

        // The arrow and everything drawn on it swing together. The container has no size and sits at
        // the tip, so its anchor (where it turns and scales from) is the tip: the arrow keeps pointing
        // where it pointed while its tail wags.
        [glowLayer, body, traceLayer, dots].forEach { wiggle.addSublayer($0) }
        setupSparks()
        [sparks, wiggle, labelBg, debugDot].forEach { root.addSublayer($0) }
        apply(.idle)
    }

    // MARK: glass

    /// How much of the color the glass keeps: enough to read on any background, with a hint of what is behind it.
    static let tint: CGFloat = 0.86

    /// The arrow with softened corners, as cut glass has: the tip least, so it still points.
    static let glassPath: CGPath = {
        let p = CGMutablePath()
        let n = arrow.count, radii: [CGFloat] = [0.35, 0.3, 1.4, 0.3]  // sharp corners: a little radius goes a long way
        let mid = CGPoint(x: (arrow[n - 1].x + arrow[0].x) / 2, y: (arrow[n - 1].y + arrow[0].y) / 2)
        p.move(to: mid)
        for i in 0..<n { p.addArc(tangent1End: arrow[i], tangent2End: arrow[(i + 1) % n], radius: radii[i]) }
        p.closeSubpath()
        return p
    }()

    /// The light in the glass: gradients cut to the arrow, on top of its color, so every state color (grey, red)
    /// becomes glass too and the arrow's own fades carry it along. Colors come from paint.
    /// Calls: CAGradientLayer, CAShapeLayer. Needs: glassPath.
    private func setupGlass() {
        let box = CGRect(x: -1, y: -1, width: 21, height: 21)
        /// The arrow as a mask for a layer covering `box`. Calls: CAShapeLayer.
        func cut(stroke: CGFloat? = nil) -> CAShapeLayer {
            let m = stroke == nil ? CAShapeLayer() : rimShape
            m.path = Self.glassPath
            m.frame = CGRect(x: 1, y: 1, width: 20, height: 20)
            m.fillColor = stroke == nil ? NSColor.black.cgColor : nil
            m.strokeColor = stroke == nil ? nil : NSColor.black.cgColor
            m.lineWidth = stroke ?? 0
            m.lineJoin = .round
            return m
        }
        glass.frame = box
        glass.mask = cut()
        for l in [depth, sheen, glint] { l.frame = glass.bounds; glass.addSublayer(l) }
        depth.startPoint = CGPoint(x: 0.25, y: 0.25); depth.endPoint = CGPoint(x: 0.8, y: 0.8)
        depth.locations = [0, 0.45, 1]
        sheen.startPoint = CGPoint(x: 0.55, y: 0.05); sheen.endPoint = CGPoint(x: 0.36, y: 0.5)
        sheen.colors = [0.72, 0.34, 0.0].map { NSColor.white.withAlphaComponent($0).cgColor }
        sheen.locations = [0, 0.55, 1]
        glint.type = .radial
        glint.colors = [0.95, 0.35, 0.0].map { NSColor.white.withAlphaComponent($0).cgColor }
        glint.locations = [0, 0.4, 1]
        glint.startPoint = CGPoint(x: 0.27, y: 0.22); glint.endPoint = CGPoint(x: 0.45, y: 0.36)
        rim.frame = box
        rim.startPoint = CGPoint(x: 0.1, y: 0.05); rim.endPoint = CGPoint(x: 0.75, y: 0.8)
        rim.locations = [0, 0.5, 1]
        rim.mask = cut(stroke: 1.3)
        body.addSublayer(glass)
        body.addSublayer(rim)
    }

    // MARK: release (celebrate)

    /// The two kinds of spark: soft round ones in the buddy's color, and a few four-point twinkles a
    /// little paler (paint colors them, so they follow buddy.color). Both are white images tinted
    /// by the cell color. Calls: sparkImage. Needs: nothing.
    private func setupSparks() {
        sparks.emitterPosition = Self.glowCentre
        sparks.emitterShape = .circle
        sparks.emitterMode = .outline
        sparks.emitterSize = CGSize(width: 12, height: 12)
        sparks.renderMode = .unordered
        sparks.birthRate = 0
        let scale = NSScreen.main?.backingScaleFactor ?? 2
        let dot = CAEmitterCell()
        dot.name = "dot"
        dot.contents = Self.sparkImage(star: false)
        dot.contentsScale = scale
        dot.birthRate = 220          // about 15 in the 0.07 s burst
        dot.lifetime = 0.5
        dot.lifetimeRange = 0.15
        dot.velocity = 95
        dot.velocityRange = 35
        dot.emissionRange = .pi * 2
        dot.yAcceleration = 120      // a little gravity (the layer is flipped: +y is down)
        dot.scale = 0.55
        dot.scaleRange = 0.2
        dot.scaleSpeed = -0.9
        dot.alphaSpeed = -1.7
        let star = CAEmitterCell()
        star.name = "star"
        star.contents = Self.sparkImage(star: true)
        star.contentsScale = scale
        star.birthRate = 70          // about 5
        star.lifetime = 0.6
        star.lifetimeRange = 0.15
        star.velocity = 70
        star.velocityRange = 25
        star.emissionRange = .pi * 2
        star.yAcceleration = 80
        star.scale = 0.6
        star.scaleRange = 0.15
        star.scaleSpeed = -0.7
        star.spin = 4
        star.spinRange = 4
        star.alphaSpeed = -1.4
        sparks.emitterCells = [dot, star]
    }

    /// A white spark image: a soft round dot, or a four-point twinkle. 24 px; the cells shrink it.
    /// Calls: CGContext. Needs: nothing.
    private static func sparkImage(star: Bool) -> CGImage? {
        let n = 24
        guard let ctx = CGContext(data: nil, width: n, height: n, bitsPerComponent: 8, bytesPerRow: 0,
                                  space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        let c = CGFloat(n) / 2
        if star {
            let p = CGMutablePath()
            let (r, w) = (c - 1, CGFloat(2.6))  // long points, narrow waist
            p.move(to: CGPoint(x: c, y: c - r))
            p.addQuadCurve(to: CGPoint(x: c + r, y: c), control: CGPoint(x: c + w, y: c - w))
            p.addQuadCurve(to: CGPoint(x: c, y: c + r), control: CGPoint(x: c + w, y: c + w))
            p.addQuadCurve(to: CGPoint(x: c - r, y: c), control: CGPoint(x: c - w, y: c + w))
            p.addQuadCurve(to: CGPoint(x: c, y: c - r), control: CGPoint(x: c - w, y: c - w))
            ctx.addPath(p)
            ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
            ctx.fillPath()
        } else {
            let colours = [CGColor(red: 1, green: 1, blue: 1, alpha: 1), CGColor(red: 1, green: 1, blue: 1, alpha: 0.9),
                           CGColor(red: 1, green: 1, blue: 1, alpha: 0)] as CFArray
            guard let g = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: colours,
                                     locations: [0, 0.45, 1]) else { return nil }
            ctx.drawRadialGradient(g, startCenter: CGPoint(x: c, y: c), startRadius: 0,
                                   endCenter: CGPoint(x: c, y: c), endRadius: c, options: [])
        }
        return ctx.makeImage()
    }

    /// The keys were let go (a question or a dictation is done): the arrow wiggles about its tip with a
    /// quick springy pop, and a little burst of sparks in the buddy's color flies out of it and fades.
    /// About half a second, and nothing waits for it. Calling it again mid-way starts it over.
    /// Reduce Motion: nothing moves; the sparks appear around the arrow where they are born and fade.
    /// Calls: ReleaseWiggle.keyframes, CAKeyframeAnimation, CASpringAnimation, burst. Needs: nothing.
    func celebrate() {
        reduceMotion = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        if !reduceMotion {
            let k = ReleaseWiggle.keyframes()
            let swing = CAKeyframeAnimation(keyPath: "transform.rotation.z")
            swing.values = k.values.map { NSNumber(value: $0) }
            swing.keyTimes = k.times.map { NSNumber(value: $0) }
            swing.duration = ReleaseWiggle.duration
            swing.calculationMode = .linear
            let pop = CASpringAnimation(keyPath: "transform.scale")
            pop.fromValue = 1.16
            pop.toValue = 1
            pop.mass = 0.6
            pop.stiffness = 420
            pop.damping = 11
            pop.duration = pop.settlingDuration
            wiggle.add(swing, forKey: "wiggle")  // the same keys replace a wiggle still running
            wiggle.add(pop, forKey: "pop")
        }
        burst(still: reduceMotion)
    }

    /// Emit about 20 sparks in 0.07 s. `still` (Reduce Motion): they keep their place and only fade.
    /// Calls: CAEmitterLayer. Needs: setupSparks.
    private func burst(still: Bool) {
        CATransaction.begin()
        CATransaction.setDisableActions(true)  // the emitter's own properties must not fade in
        for (cell, velocity, gravity, spin) in [("dot", 95.0, 120.0, 0.0), ("star", 70.0, 80.0, 4.0)] {
            sparks.setValue(still ? 0 : velocity, forKeyPath: "emitterCells.\(cell).velocity")
            sparks.setValue(still ? 0 : velocity * 0.37, forKeyPath: "emitterCells.\(cell).velocityRange")
            sparks.setValue(still ? 0 : gravity, forKeyPath: "emitterCells.\(cell).yAcceleration")
            sparks.setValue(still ? 0 : spin, forKeyPath: "emitterCells.\(cell).spin")
        }
        sparks.beginTime = CACurrentMediaTime()  // start the burst now, not as if it had been running
        sparks.birthRate = 1
        CATransaction.commit()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.07) { [weak self] in
            CATransaction.begin()
            CATransaction.setDisableActions(true)
            self?.sparks.birthRate = 0
            CATransaction.commit()
        }
    }

    /// Show the red dot while captures are being saved. Calls: nothing. Needs: settings.update debug.save_captures.
    func setRecordingIndicator(_ on: Bool) { debugDot.isHidden = !on }

    /// Recolor the arrow, the thinking dots and the whole glow, crossfading over 0.3 s. Safe in any
    /// state: running glow animations keep going in the new color. Calls: Palette, paint.
    /// Needs: settings buddy.color (OverlayManager.setAccent).
    func setColor(_ c: HexColor) {
        palette = Palette(c)
        CATransaction.begin()
        CATransaction.setAnimationDuration(0.3)
        paint()
        CATransaction.commit()
    }

    /// Put the palette on every layer that uses it. The arrow is grey while offline or loading (the
    /// dots too while loading) and red on error; while busy its rim dims to a track for the
    /// spinner. Its shadow is the color only while glowing. Calls: glowColors.
    /// Needs: state, glow, reduceMotion.
    private func paint() {
        let a = palette.accent.cgColor
        let loading = state == .loading
        let grey = NSColor.systemGray.cgColor
        let color = state == .offline || loading ? NSColor.systemGray : state == .error ? NSColor.systemRed : palette.accent
        body.fillColor = color.withAlphaComponent(Self.tint).cgColor
        body.strokeColor = nil
        let deep = color.blended(withFraction: 0.5, of: .black) ?? color
        depth.colors = [0.0, 0.12, 0.62].map { deep.withAlphaComponent($0).cgColor }
        // While busy the rim dims to a track for the spinner.
        let k: CGFloat = busy && !reduceMotion ? 0.4 : 1
        rim.colors = [1.0, 0.72, 0.5].map { NSColor.white.withAlphaComponent($0 * k).cgColor }
        body.shadowColor = glow == .off ? NSColor.black.cgColor : a
        bloom.fillColor = a
        bloom.shadowColor = a
        dot.backgroundColor = loading ? grey : a
        sparks.setValue(a, forKeyPath: "emitterCells.dot.color")
        sparks.setValue(palette.wave.cgColor, forKeyPath: "emitterCells.star.color")  // core is too pale on light pages
        aura.colors = Self.glowColors(palette.core, peak: 0.8)
        wave.colors = Self.glowColors(palette.wave, peak: 0.3, profile: Self.wavefront)
    }

    /// Switch the look and animation for a state (error blinks, then returns to idle). Applying the
    /// state it is already in keeps running animations going (the brain repeats "loading" with each
    /// progress update), and so does moving between thinking and loading: the dots and the spinner
    /// carry on, only the color changes. Calls: paint, setGlow, setTracer, CABasicAnimation.
    /// Needs: nothing.
    func apply(_ s: State) {
        state = s
        reduceMotion = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        CATransaction.begin()
        CATransaction.setAnimationDuration(0.2)
        body.removeAnimation(forKey: "blink")
        if !busy { dot.removeAnimation(forKey: "shimmer") }
        paint()  // before setGlow, which fades the arrow's shadow color on its own timing
        setGlow(s == .speaking ? .speaking : s == .listening ? .listening : .off)
        setTracer(busy)
        switch s {
        case .idle:
            body.opacity = 0.9; dots.opacity = 0
        case .offline:
            body.opacity = 0.3; dots.opacity = 0
        case .listening:
            body.opacity = 1; dots.opacity = 0
        case .thinking, .loading:
            body.opacity = s == .loading ? 0.75 : 1; dots.opacity = 1  // loading is dull
            if dot.animation(forKey: "shimmer") == nil {
                let a = CABasicAnimation(keyPath: "opacity")
                a.fromValue = 0.2; a.toValue = 1; a.duration = 0.45; a.autoreverses = true; a.repeatCount = .infinity
                dot.add(a, forKey: "shimmer")
            }
        case .speaking:
            body.opacity = 1; dots.opacity = 0
        case .error:
            body.opacity = 1; dots.opacity = 0
            let a = CABasicAnimation(keyPath: "opacity")
            a.fromValue = 1; a.toValue = 0.1; a.duration = 0.18; a.autoreverses = true; a.repeatCount = 2
            body.add(a, forKey: "blink")
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) { [weak self] in
                if self?.state == .error { self?.apply(.idle) }
            }
        }
        CATransaction.commit()
    }

    // MARK: busy spinner (thinking and loading)

    /// The arrow's corners, clockwise from the tip (top-left origin).
    static let arrow = [CGPoint(x: 0, y: 0), CGPoint(x: 18, y: 7), CGPoint(x: 9, y: 9), CGPoint(x: 7, y: 18)]
    /// Length of the arrow's outline in points (about 57).
    static let perimeter: CGFloat = zip(arrow, arrow.dropFirst() + [arrow[0]]).reduce(0) { $0 + hypot($1.1.x - $1.0.x, $1.1.y - $1.0.y) }
    static let tailLength = perimeter * 0.42   // the soft trail, about 24 pt
    static let headLength = perimeter * 0.16   // the bright head, about 9 pt
    static let lap: CFTimeInterval = 1.1       // seconds for one trip round the outline

    /// Show or hide the outline spinner: the head and its tail run clockwise round the arrow, one lap
    /// every 1.1 s. Reduce Motion leaves it off (the dots still say "busy"). When it stops, it fades
    /// out before the strokes stop moving. Calls: CABasicAnimation. Needs: reduceMotion.
    private func setTracer(_ on: Bool) {
        let run = on && !reduceMotion
        traceLayer.opacity = run ? 1 : 0
        guard run else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { [weak self] in
                guard let self, !self.busy else { return }
                for l in [self.traceHead, self.traceTail] { l.removeAnimation(forKey: "trace") }
            }
            return
        }
        let L = Self.perimeter
        for l in [traceTail, traceHead] where l.animation(forKey: "trace") == nil {
            // the phase falls by one outline per lap, so the dash moves forward (clockwise)
            let start = l.lineDashPhase + L
            let a = CABasicAnimation(keyPath: "lineDashPhase")
            a.fromValue = start; a.toValue = start - L
            a.duration = Self.lap; a.repeatCount = .infinity
            a.timingFunction = CAMediaTimingFunction(name: .linear)
            a.beginTime = traceLayer.convertTime(CACurrentMediaTime(), from: nil)  // both strokes in step
            l.add(a, forKey: "trace")
        }
    }

    // MARK: glow

    /// Which glow is showing: none, the voice-driven listening glow, or the radiating speaking glow.
    private enum Glow { case off, listening, speaking }

    static let glowCentre = CGPoint(x: 8.5, y: 8.5)  // visual centre of the arrow
    static let wavePeriod: CFTimeInterval = 2.7

    /// Light brightest at the centre, fading like a Gaussian: no visible rim.
    static let glowFalloff: [(CGFloat, CGFloat)] = [(0, 1), (0.12, 0.92), (0.25, 0.71), (0.38, 0.45), (0.5, 0.25),
                                                    (0.62, 0.12), (0.75, 0.044), (0.88, 0.013), (1, 0)]
    /// A broad, soft band of light (Gaussian on both sides) that reads as a wave moving outward, not a ring.
    static let wavefront: [(CGFloat, CGFloat)] = [(0, 0.10), (0.15, 0.22), (0.3, 0.5), (0.42, 0.82), (0.52, 1),
                                                  (0.62, 0.82), (0.74, 0.45), (0.86, 0.15), (1, 0)]

    /// Shape a radial gradient layer as soft light along a radial profile of (radius 0...1, strength 0...1).
    /// Its colors come from glowColors with the same profile (paint).
    /// Calls: nothing. Needs: the layer, the radius in points and the centre.
    private static func softLight(_ l: CAGradientLayer, radius: CGFloat, centre: CGPoint,
                                  profile: [(CGFloat, CGFloat)] = glowFalloff) {
        l.type = .radial
        l.locations = profile.map { NSNumber(value: Double($0.0)) }
        l.startPoint = CGPoint(x: 0.5, y: 0.5)
        l.endPoint = CGPoint(x: 1, y: 1)
        l.frame = CGRect(x: centre.x - radius, y: centre.y - radius, width: radius * 2, height: radius * 2)
    }

    /// The gradient colors for soft light of one color: its alpha follows the profile up to `peak`.
    /// Calls: nothing. Needs: the color, the peak alpha and the profile softLight was given.
    private static func glowColors(_ colour: NSColor, peak: CGFloat, profile: [(CGFloat, CGFloat)] = glowFalloff) -> [CGColor] {
        profile.map { colour.withAlphaComponent(peak * $0.1).cgColor }
    }

    /// Switch the glow. Listening: a low steady glow that brightens and swells with your voice
    /// (setLevel). Speaking: the aura and the arrow's glow breathe, and two soft pulses of light
    /// swell out of the arrow in turn and dissolve. Off: everything fades out over 0.35 s.
    /// Reduce Motion keeps the light and drops the movement (no pulses, breathing or swelling).
    /// Calls: CABasicAnimation, CAAnimationGroup, applyVoice, NSWorkspace. Needs: nothing.
    private func setGlow(_ g: Glow) {
        let was = glow
        glow = g
        // Speaking motion animates the same properties the voice drives, and an animation overrides
        // the value under it, so it goes as soon as we are not speaking (off keeps it for the fade).
        if g != .speaking { body.removeAnimation(forKey: "glow") }
        if g == .listening { for (l, k) in [(aura, "breathe"), (wave, "radiate"), (bloom, "glow")] { l.removeAnimation(forKey: k) } }

        CATransaction.begin()
        CATransaction.setAnimationDuration(g == .off ? 0.35 : 0.3)
        glowLayer.opacity = g == .off ? 0 : 1
        if g != .off { waves.isHidden = g == .listening || reduceMotion }
        body.shadowColor = (g == .off ? NSColor.black : palette.accent).cgColor
        body.shadowOpacity = g == .off ? 0.3 : 1
        body.shadowRadius = g == .off ? 2 : 6
        body.shadowOffset = g == .off ? CGSize(width: 0, height: -1) : .zero
        switch g {
        case .listening:
            voice = 0
            applyVoice()
        case .speaking:
            aura.transform = CATransform3DIdentity; aura.opacity = 1
            bloom.shadowRadius = 14; bloom.shadowOpacity = 1
        case .off:
            break
        }
        CATransaction.commit()

        switch g {
        case .off:
            guard was == .speaking else { return }
            // the light inside the container keeps moving while it fades, then stops
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { [weak self] in
                guard let self, self.glow != .speaking else { return }
                for (l, k) in [(self.aura, "breathe"), (self.wave, "radiate"), (self.bloom, "glow")] { l.removeAnimation(forKey: k) }
            }
        case .listening:
            return
        case .speaking:
            guard !reduceMotion else { return }
            if aura.animation(forKey: "breathe") == nil {
                let swell = CABasicAnimation(keyPath: "transform.scale")
                swell.fromValue = 0.92; swell.toValue = 1.08
                let glow = CABasicAnimation(keyPath: "opacity")
                glow.fromValue = 0.8; glow.toValue = 1
                let g = CAAnimationGroup()
                g.animations = [swell, glow]
                g.duration = 1.4; g.autoreverses = true; g.repeatCount = .infinity
                g.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
                aura.add(g, forKey: "breathe")
            }
            if wave.animation(forKey: "radiate") == nil {
                let grow = CABasicAnimation(keyPath: "transform.scale")
                grow.fromValue = 0.2; grow.toValue = 1
                grow.timingFunction = CAMediaTimingFunction(controlPoints: 0.2, 0.8, 0.2, 1)
                let fade = CAKeyframeAnimation(keyPath: "opacity")
                fade.values = [0, 1, 0.3, 0]; fade.keyTimes = [0, 0.1, 0.5, 1]
                let g = CAAnimationGroup()
                g.animations = [grow, fade]
                g.duration = Self.wavePeriod; g.repeatCount = .infinity
                wave.add(g, forKey: "radiate")
            }
            // the arrow's own glow breathes with the aura
            for (l, from, to) in [(body, 5.0, 8.0), (bloom, 11.0, 17.0)] where l.animation(forKey: "glow") == nil {
                let a = CABasicAnimation(keyPath: "shadowRadius")
                a.fromValue = from; a.toValue = to
                a.duration = 1.4; a.autoreverses = true; a.repeatCount = .infinity
                a.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
                l.add(a, forKey: "glow")
            }
        }
    }

    /// Listening glow for the current voice level: quiet is a low steady glow, talking brightens
    /// it and swells it outward (brightness only under Reduce Motion). Calls: nothing. Needs: voice.
    private func applyVoice() {
        let v = voice
        aura.opacity = Float(0.7 + 0.3 * v)
        let k = reduceMotion ? 1 : 0.8 + 0.5 * v
        aura.transform = CATransform3DMakeScale(k, k, 1)
        bloom.shadowRadius = 10 + 9 * v
        bloom.shadowOpacity = Float(0.75 + 0.25 * v)
        body.shadowRadius = 5 + 4 * v
    }

    /// Mic level (RMS, about 47 times a second) drives the listening glow: quick to brighten,
    /// slow to settle, eased between updates. Calls: applyVoice. Needs: MicCapture.onLevel.
    func setLevel(_ level: Float) {
        guard state == .listening else { return }
        let target = CGFloat(min(1, level * 6))
        voice += (target - voice) * (target > voice ? 0.5 : 0.12)
        CATransaction.begin()
        CATransaction.setAnimationDuration(0.08)
        CATransaction.setAnimationTimingFunction(CAMediaTimingFunction(name: .linear))
        applyVoice()
        CATransaction.commit()
    }

    /// Show (or hide, for nil) the label bubble beside the tip. Calls: CATransaction. Needs: nothing.
    func showLabel(_ text: String?) {
        CATransaction.begin()
        CATransaction.setAnimationDuration(0.2)
        guard let text, !text.isEmpty else { labelBg.opacity = 0; CATransaction.commit(); return }
        labelLayer.string = text
        let w = min(260, (text as NSString).size(withAttributes: [.font: NSFont.systemFont(ofSize: 12, weight: .semibold)]).width + 18)
        labelBg.frame = CGRect(x: 22, y: 22, width: w, height: 22)
        labelLayer.frame = CGRect(x: 0, y: 3, width: w, height: 16)
        labelBg.opacity = 1
        CATransaction.commit()
    }
}
