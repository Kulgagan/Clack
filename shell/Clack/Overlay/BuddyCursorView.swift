// BuddyCursorView.swift: draws the buddy cursor and its states with Core Animation.
//
// Calls: CAShapeLayer / CAGradientLayer / CAReplicatorLayer / CATextLayer, CABasicAnimation,
//     NSWorkspace (Reduce Motion).
// Needs: nothing else.
// Used by: Overlay/BuddyPanel.swift (hosts it), Overlay/OverlayManager.swift and
//     App/TurnController.swift (apply(state) from brain status messages, mic level, labels,
//     red recording dot when debug.save_captures is on).

import AppKit
import QuartzCore

/// The buddy cursor's look (BUILD.md 13.2): a small accent-colored pointer with
/// state visuals (idle, listening, thinking, speaking, error) and a label bubble.
/// Listening and speaking are a glow around the arrow, never a hard-edged shape: listening
/// follows your voice, speaking breathes and radiates on its own.
/// Movement (follow spring, Bezier flights) lives in BuddyPanel. Drawn with Core
/// Animation layers instead of SwiftUI for precise per-frame control.
final class BuddyCursorView: NSView {
    /// Visual states, matching the brain's status values plus offline.
    enum State: String { case idle, listening, thinking, speaking, loading, error, offline }

    static let accent = NSColor(calibratedRed: 1.0, green: 0.353, blue: 0.212, alpha: 1)

    private let body = CAShapeLayer()
    private let dots = CAReplicatorLayer()
    private let dot = CALayer()
    private let glowLayer = CALayer()          // listening/speaking: holds all the light below; fading it fades all of it
    private let bloom = CAShapeLayer()         // wide glow in the arrow's own shape
    private let aura = CAGradientLayer()       // ambient light around the arrow
    private let waves = CAReplicatorLayer()    // speaking only: soft light radiating outward
    private let wave = CAGradientLayer()
    private let labelLayer = CATextLayer()
    private let labelBg = CALayer()
    private let debugDot = CALayer()
    private(set) var state: State = .idle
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

    /// Build the layers: arrow body, glow (bloom, aura, waves), thinking dots, label bubble, debug dot. Calls: apply(.idle). Needs: nothing.
    private func setup() {
        guard let root = layer else { return }
        let path = CGMutablePath()  // a rounded arrow pointing up-left
        path.move(to: CGPoint(x: 0, y: 0))
        path.addLine(to: CGPoint(x: 18, y: 7))
        path.addLine(to: CGPoint(x: 9, y: 9))
        path.addLine(to: CGPoint(x: 7, y: 18))
        path.closeSubpath()
        body.path = path
        body.fillColor = Self.accent.cgColor
        body.strokeColor = NSColor.white.withAlphaComponent(0.9).cgColor
        body.lineWidth = 1.5
        body.lineJoin = .round
        body.frame = CGRect(x: 0, y: 0, width: 20, height: 20)
        body.shadowColor = NSColor.black.cgColor
        body.shadowOpacity = 0.3
        body.shadowRadius = 2
        body.shadowOffset = CGSize(width: 0, height: -1)

        // The glow, with no edge anywhere: the arrow glows along its own outline (body shadow plus
        // a wider bloom in the same shape) over a small warm aura. Speaking adds soft pulses that
        // swell out and dissolve. Every radial layer uses a Gaussian-like falloff; a linear one
        // reads as a disc with a rim.
        bloom.path = path
        bloom.frame = body.frame
        bloom.fillColor = Self.accent.cgColor
        bloom.shadowColor = Self.accent.cgColor
        bloom.shadowOffset = .zero
        bloom.shadowRadius = 13
        bloom.shadowOpacity = 0.8

        let c = Self.glowCentre
        Self.softLight(aura, colour: Self.warmCore, peak: 0.55, radius: 26, centre: c)

        Self.softLight(wave, colour: Self.waveLight, peak: 0.22, radius: 48, centre: c, profile: Self.wavefront)
        wave.opacity = 0  // only the animation shows it
        waves.addSublayer(wave)
        waves.instanceCount = 2
        waves.instanceDelay = Self.wavePeriod / 2
        // The container's opacity is the on/off switch. The children animate their own opacity
        // (breathing, pulses), and an animation on a property overrides a fade of that same property.
        [waves, aura, bloom].forEach { glowLayer.addSublayer($0) }
        glowLayer.opacity = 0

        dot.frame = CGRect(x: 22, y: 20, width: 5, height: 5)
        dot.cornerRadius = 2.5
        dot.backgroundColor = Self.accent.cgColor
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

        [glowLayer, body, dots, labelBg, debugDot].forEach { root.addSublayer($0) }
        apply(.idle)
    }

    /// Show the red dot while captures are being saved. Calls: nothing. Needs: settings.update debug.save_captures.
    func setRecordingIndicator(_ on: Bool) { debugDot.isHidden = !on }

    /// Switch the look and animation for a state (error blinks, then returns to idle). Calls: CABasicAnimation. Needs: nothing.
    func apply(_ s: State) {
        state = s
        CATransaction.begin()
        CATransaction.setAnimationDuration(0.2)
        body.removeAnimation(forKey: "blink")
        dot.removeAnimation(forKey: "shimmer")
        body.fillColor = Self.accent.cgColor
        setGlow(s == .speaking ? .speaking : s == .listening ? .listening : .off)
        switch s {
        case .idle:
            body.opacity = 0.55; dots.opacity = 0
        case .offline:
            body.opacity = 0.3; dots.opacity = 0
            body.fillColor = NSColor.systemGray.cgColor
        case .listening:
            body.opacity = 1; dots.opacity = 0
        case .thinking, .loading:
            body.opacity = 1; dots.opacity = 1
            let a = CABasicAnimation(keyPath: "opacity")
            a.fromValue = 0.2; a.toValue = 1; a.duration = 0.45; a.autoreverses = true; a.repeatCount = .infinity
            dot.add(a, forKey: "shimmer")
        case .speaking:
            body.opacity = 1; dots.opacity = 0
        case .error:
            body.opacity = 1; dots.opacity = 0
            body.fillColor = NSColor.systemRed.cgColor
            let a = CABasicAnimation(keyPath: "opacity")
            a.fromValue = 1; a.toValue = 0.1; a.duration = 0.18; a.autoreverses = true; a.repeatCount = 2
            body.add(a, forKey: "blink")
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.2) { [weak self] in
                if self?.state == .error { self?.apply(.idle) }
            }
        }
        CATransaction.commit()
    }

    // MARK: glow

    /// Which glow is showing: none, the voice-driven listening glow, or the radiating speaking glow.
    private enum Glow { case off, listening, speaking }

    static let warmCore = NSColor(calibratedRed: 1.0, green: 0.66, blue: 0.52, alpha: 1)
    static let waveLight = NSColor(calibratedRed: 1.0, green: 0.52, blue: 0.36, alpha: 1)  // lighter than accent: reads as light on dark
    static let glowCentre = CGPoint(x: 8.5, y: 8.5)  // visual centre of the arrow
    static let wavePeriod: CFTimeInterval = 2.7

    /// Light brightest at the centre, fading like a Gaussian: no visible rim.
    static let glowFalloff: [(CGFloat, CGFloat)] = [(0, 1), (0.12, 0.92), (0.25, 0.71), (0.38, 0.45), (0.5, 0.25),
                                                    (0.62, 0.12), (0.75, 0.044), (0.88, 0.013), (1, 0)]
    /// A broad, soft band of light (Gaussian on both sides) that reads as a wave moving outward, not a ring.
    static let wavefront: [(CGFloat, CGFloat)] = [(0, 0.10), (0.15, 0.22), (0.3, 0.5), (0.42, 0.82), (0.52, 1),
                                                  (0.62, 0.82), (0.74, 0.45), (0.86, 0.15), (1, 0)]

    /// Fill a radial gradient layer with soft light along a radial profile of (radius 0...1, strength 0...1).
    /// Calls: nothing. Needs: the layer, its colour, the peak alpha, the radius in points and the centre.
    private static func softLight(_ l: CAGradientLayer, colour: NSColor, peak: CGFloat, radius: CGFloat, centre: CGPoint,
                                  profile: [(CGFloat, CGFloat)] = glowFalloff) {
        l.type = .radial
        l.colors = profile.map { colour.withAlphaComponent(peak * $0.1).cgColor }
        l.locations = profile.map { NSNumber(value: Double($0.0)) }
        l.startPoint = CGPoint(x: 0.5, y: 0.5)
        l.endPoint = CGPoint(x: 1, y: 1)
        l.frame = CGRect(x: centre.x - radius, y: centre.y - radius, width: radius * 2, height: radius * 2)
    }

    /// Switch the glow. Listening: a low steady glow that brightens and swells with your voice
    /// (setLevel). Speaking: the aura and the arrow's glow breathe, and two soft pulses of light
    /// swell out of the arrow in turn and dissolve. Off: everything fades out over 0.35 s.
    /// Reduce Motion keeps the light and drops the movement (no pulses, breathing or swelling).
    /// Calls: CABasicAnimation, CAAnimationGroup, applyVoice, NSWorkspace. Needs: nothing.
    private func setGlow(_ g: Glow) {
        let was = glow
        glow = g
        reduceMotion = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        // Speaking motion animates the same properties the voice drives, and an animation overrides
        // the value under it, so it goes as soon as we are not speaking (off keeps it for the fade).
        if g != .speaking { body.removeAnimation(forKey: "glow") }
        if g == .listening { for (l, k) in [(aura, "breathe"), (wave, "radiate"), (bloom, "glow")] { l.removeAnimation(forKey: k) } }

        CATransaction.begin()
        CATransaction.setAnimationDuration(g == .off ? 0.35 : 0.3)
        glowLayer.opacity = g == .off ? 0 : 1
        if g != .off { waves.isHidden = g == .listening || reduceMotion }
        body.shadowColor = (g == .off ? NSColor.black : Self.accent).cgColor
        body.shadowOpacity = g == .off ? 0.3 : 1
        body.shadowRadius = g == .off ? 2 : 5
        body.shadowOffset = g == .off ? CGSize(width: 0, height: -1) : .zero
        switch g {
        case .listening:
            voice = 0
            applyVoice()
        case .speaking:
            aura.transform = CATransform3DIdentity; aura.opacity = 1
            bloom.shadowRadius = 13; bloom.shadowOpacity = 0.8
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
                glow.fromValue = 0.72; glow.toValue = 1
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
            for (l, from, to) in [(body, 4.0, 7.0), (bloom, 10.0, 16.0)] where l.animation(forKey: "glow") == nil {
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
        aura.opacity = Float(0.55 + 0.45 * v)
        let k = reduceMotion ? 1 : 0.8 + 0.5 * v
        aura.transform = CATransform3DMakeScale(k, k, 1)
        bloom.shadowRadius = 9 + 9 * v
        bloom.shadowOpacity = Float(0.55 + 0.4 * v)
        body.shadowRadius = 4 + 4 * v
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
