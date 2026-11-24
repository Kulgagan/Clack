// BuddyCursorView.swift: draws the buddy cursor and its states with Core Animation.
//
// Calls: CAShapeLayer / CAReplicatorLayer / CATextLayer, CABasicAnimation.
// Needs: nothing else.
// Used by: Overlay/BuddyPanel.swift (hosts it), Overlay/OverlayManager.swift and
//     App/TurnController.swift (apply(state) from brain status messages, mic level, labels,
//     red recording dot when debug.save_captures is on).

import AppKit
import QuartzCore

/// The buddy cursor's look (BUILD.md 13.2): a small accent-colored pointer with
/// state visuals (idle, listening, thinking, speaking, error) and a label bubble.
/// Movement (follow spring, Bezier flights) lives in BuddyPanel. Drawn with Core
/// Animation layers instead of SwiftUI for precise per-frame control.
final class BuddyCursorView: NSView {
    /// Visual states, matching the brain's status values plus offline.
    enum State: String { case idle, listening, thinking, speaking, loading, error, offline }

    static let accent = NSColor(calibratedRed: 1.0, green: 0.353, blue: 0.212, alpha: 1)

    private let body = CAShapeLayer()
    private let ring = CAShapeLayer()
    private let dots = CAReplicatorLayer()
    private let dot = CALayer()
    private let glow = CALayer()
    private let labelLayer = CATextLayer()
    private let labelBg = CALayer()
    private let debugDot = CALayer()
    private(set) var state: State = .idle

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

    /// Build the layers: arrow body, glow, listening ring, thinking dots, label bubble, debug dot. Calls: apply(.idle). Needs: nothing.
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

        glow.frame = CGRect(x: -8, y: -8, width: 36, height: 36)
        glow.cornerRadius = 18
        glow.backgroundColor = Self.accent.withAlphaComponent(0.25).cgColor
        glow.opacity = 0

        ring.path = CGPath(ellipseIn: CGRect(x: -6, y: -6, width: 32, height: 32), transform: nil)
        ring.fillColor = nil
        ring.strokeColor = Self.accent.withAlphaComponent(0.8).cgColor
        ring.lineWidth = 2
        ring.opacity = 0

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

        [glow, ring, body, dots, labelBg, debugDot].forEach { root.addSublayer($0) }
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
        ring.removeAnimation(forKey: "pulse")
        dot.removeAnimation(forKey: "shimmer")
        glow.removeAnimation(forKey: "glow")
        body.fillColor = Self.accent.cgColor
        switch s {
        case .idle:
            body.opacity = 0.55; ring.opacity = 0; dots.opacity = 0; glow.opacity = 0
        case .offline:
            body.opacity = 0.3; ring.opacity = 0; dots.opacity = 0; glow.opacity = 0
            body.fillColor = NSColor.systemGray.cgColor
        case .listening:
            body.opacity = 1; dots.opacity = 0; glow.opacity = 0; ring.opacity = 1
            let a = CABasicAnimation(keyPath: "transform.scale")
            a.fromValue = 0.9; a.toValue = 1.15; a.duration = 0.6; a.autoreverses = true; a.repeatCount = .infinity
            ring.add(a, forKey: "pulse")
        case .thinking, .loading:
            body.opacity = 1; ring.opacity = 0; glow.opacity = 0; dots.opacity = 1
            let a = CABasicAnimation(keyPath: "opacity")
            a.fromValue = 0.2; a.toValue = 1; a.duration = 0.45; a.autoreverses = true; a.repeatCount = .infinity
            dot.add(a, forKey: "shimmer")
        case .speaking:
            body.opacity = 1; ring.opacity = 0; dots.opacity = 0; glow.opacity = 1
            let a = CABasicAnimation(keyPath: "opacity")
            a.fromValue = 0.5; a.toValue = 1; a.duration = 0.9; a.autoreverses = true; a.repeatCount = .infinity
            glow.add(a, forKey: "glow")
        case .error:
            body.opacity = 1; ring.opacity = 0; dots.opacity = 0; glow.opacity = 0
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

    /// Mic level 0...1 drives the listening ring.
    /// Calls: nothing. Needs: MicCapture.onLevel.
    func setLevel(_ level: Float) {
        guard state == .listening else { return }
        let w = 1.5 + CGFloat(min(1, level * 6)) * 3.5
        ring.lineWidth = w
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
