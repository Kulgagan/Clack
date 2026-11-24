// HexColor.swift (ClackCore): an sRGB color parsed from a hex string in settings.
//
// Calls: nothing.
// Needs: nothing.
// Used by: App/TurnController.swift (buddy.color from settings.update), Overlay/OverlayManager.swift
//     (hands it to the buddy and to overlay.html), Overlay/BuddyCursorView.swift (builds its glow from it).

import Foundation

/// An sRGB color from "#RRGGBB" (also "#RGB", and either without the "#").
public struct HexColor: Equatable, Sendable {
    /// Components, 0...1.
    public let red: Double, green: Double, blue: Double

    /// Clack's own orange: the default buddy color (settings.py DEFAULTS["buddy"]["color"]).
    public static let clack = HexColor("#FF5A36")!

    /// Parse a hex color, or nil for anything else. Calls: nothing. Needs: nothing.
    public init?(_ text: String) {
        var s = text.trimmingCharacters(in: .whitespaces)
        if s.hasPrefix("#") { s.removeFirst() }
        if s.count == 3 { s = s.map { "\($0)\($0)" }.joined() }
        guard s.count == 6, s.allSatisfy({ $0.isASCII && $0.isHexDigit }), let v = UInt32(s, radix: 16) else { return nil }
        red = Double((v >> 16) & 0xFF) / 255
        green = Double((v >> 8) & 0xFF) / 255
        blue = Double(v & 0xFF) / 255
    }

    /// The color as "#RRGGBB": only hex digits, so it is safe to hand to JavaScript or CSS.
    /// Calls: String(format:). Needs: nothing.
    public var hex: String {
        String(format: "#%02X%02X%02X", Int((red * 255).rounded()), Int((green * 255).rounded()), Int((blue * 255).rounded()))
    }
}
