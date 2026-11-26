// ReleaseWiggle.swift (ClackCore): the motion of the buddy's little wiggle when the keys are let go.
//
// Calls: nothing.
// Needs: nothing.
// Used by: Overlay/BuddyCursorView.swift (celebrate: a keyframe rotation about the arrow's tip);
//     ClackTests (the curve's shape).

import Foundation

/// A playful wiggle: the arrow swings about its tip like a damped spring (a few quick swings that
/// die away) and comes to rest exactly where it started. A rotation, not a side-to-side shake:
/// macOS shakes things sideways to say "wrong" (a rejected password), and this says "got it".
public enum ReleaseWiggle {
    /// Seconds from the release to rest.
    public static let duration: Double = 0.55
    /// The first swing, in radians (about 16 degrees).
    public static let amplitude: Double = 16 * Double.pi / 180
    /// Swings per second.
    public static let frequency: Double = 5.5
    /// Seconds for the swing to fall to about a third (e^-1).
    public static let decay: Double = 0.17

    /// The rotation in radians at time t (seconds): A * e^(-t / decay) * sin(2 pi f t), eased to exactly
    /// 0 at `duration` so the last frame is the arrow's normal pose. Calls: nothing. Needs: nothing.
    public static func angle(at t: Double) -> Double {
        guard t > 0, t < duration else { return 0 }
        let taper = 1 - pow(t / duration, 4)  // lands the small tail on 0 instead of cutting it off
        return amplitude * exp(-t / decay) * sin(2 * Double.pi * frequency * t) * taper
    }

    /// Evenly spaced samples of the curve for a linear keyframe animation: key times (0...1) and
    /// angles (radians). Enough samples that straight lines between them read as a smooth swing.
    /// Calls: angle. Needs: nothing.
    public static func keyframes(count: Int = 40) -> (times: [Double], values: [Double]) {
        let n = max(2, count)
        let times = (0..<n).map { Double($0) / Double(n - 1) }
        return (times, times.map { angle(at: $0 * duration) })
    }
}
