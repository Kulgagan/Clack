// Brand.swift: Clack's paper-and-ink look for native windows (Onboarding, the Home window's chrome).
//
// Calls: SwiftUI, AppKit, WebAssets.directory (the brand mark image).
// Needs: Resources/web/clack-mark.png, the same file as brain/clack_brain/home/clack-mark.png
//     (an ink-only cut of assets/Logo icon@2x.png).
// Used by: App/Onboarding.swift, App/StartupCard.swift, Home/HomeWindow.swift. Mirrors the tokens at the top of
//     brain/clack_brain/home/home.html; change both together.

import AppKit
import SwiftUI

/// Colours, type and window styling shared by every native Clack window.
enum Brand {
    static let paperNS = NSColor(srgbRed: 244 / 255, green: 239 / 255, blue: 230 / 255, alpha: 1)  // #F4EFE6
    static let paper = Color(nsColor: paperNS)
    static let paperHi = rgb(250, 247, 241)
    static let ink = rgb(17, 17, 17)
    static let ink2 = rgb(61, 57, 52)
    static let muted = rgb(107, 101, 92)          // 4.7:1 on paper
    static let ok = rgb(76, 117, 80)
    static let bad = rgb(163, 63, 44)             // #A33F2C, --bad in home.html
    static let rule = ink.opacity(0.09)
    static let ruleStrong = ink.opacity(0.16)
    static let dot = rgb(110, 106, 100).opacity(0.20)

    /// New York (the system serif) for the voice of the app; SF for small print.
    static func serif(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font { .system(size: size, weight: weight, design: .serif) }
    static func sans(_ size: CGFloat, _ weight: Font.Weight = .regular) -> Font { .system(size: size, weight: weight) }

    /// The one UI ease-out (no overshoot), as in home.html.
    static func ease(_ seconds: Double) -> Animation { .timingCurve(0.2, 0.8, 0.2, 1, duration: seconds) }

    static let mark: NSImage? = NSImage(contentsOf: WebAssets.directory.appendingPathComponent("clack-mark.png"))

    /// Paper window chrome: the titlebar goes transparent over the paper colour and the window
    /// stays light. The titlebar stays a real titlebar, so the window still drags from the top.
    /// Calls: NSWindow setters. Needs: nothing.
    static func dress(_ w: NSWindow) {
        w.titleVisibility = .hidden
        w.titlebarAppearsTransparent = true
        w.titlebarSeparatorStyle = .none
        w.backgroundColor = paperNS
        w.appearance = NSAppearance(named: .aqua)
    }

    private static func rgb(_ r: Double, _ g: Double, _ b: Double) -> Color {
        Color(.sRGB, red: r / 255, green: g / 255, blue: b / 255)
    }
}

/// The dotted-notebook ground: brand paper with barely visible grey dots on a 20 pt grid.
/// Calls: Canvas. Needs: nothing.
struct DotPaper: View {
    var body: some View {
        Canvas { ctx, size in
            let gap: CGFloat = 20, r: CGFloat = 0.9
            var dots = Path()
            var y = gap / 2
            while y < size.height {
                var x = gap / 2
                while x < size.width {
                    dots.addEllipse(in: CGRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r))
                    x += gap
                }
                y += gap
            }
            ctx.fill(dots, with: .color(Brand.dot))
        }
        .background(Brand.paper)
        .ignoresSafeArea()
        .accessibilityHidden(true)
    }
}

/// A thin rule between rows. Calls: nothing. Needs: nothing.
struct Hairline: View {
    var strong = false
    var body: some View { Rectangle().fill(strong ? Brand.ruleStrong : Brand.rule).frame(height: 1) }
}

/// Small uppercase label above a heading or a value. Calls: nothing. Needs: nothing.
struct Eyebrow: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text).font(Brand.sans(10.5, .semibold)).tracking(1.3).textCase(.uppercase).foregroundStyle(Brand.muted)
    }
}

// MARK: - Liquid glass button

/// Liquid-glass button. At rest: frosted glass, label slightly out of focus. On hover or keyboard
/// focus: the frost clears, the label sharpens and the button lifts toward you. Press: it settles.
/// `prominent` is the ink-glass main action; `small` the compact size for rows.
/// Calls: GlassButtonBody. Needs: nothing.
struct GlassButtonStyle: ButtonStyle {
    var prominent = false
    var small = false
    func makeBody(configuration: Configuration) -> some View {
        GlassButtonBody(label: configuration.label, pressed: configuration.isPressed, prominent: prominent, small: small)
    }
}

/// Tracks hover and focus for one glass button and animates between its looks.
/// Calls: GlassLook. Needs: nothing.
struct GlassButtonBody<Label: View>: View {
    let label: Label
    let pressed: Bool
    let prominent: Bool
    let small: Bool
    @State private var hovering = false
    @Environment(\.isFocused) private var focused

    var body: some View {
        let lit = hovering || pressed || focused
        label
            .modifier(GlassLook(lit: lit, pressed: pressed, prominent: prominent, small: small))
            .overlay(Capsule().strokeBorder(Brand.ink, lineWidth: 2).padding(-4).opacity(focused ? 1 : 0))
            .focusEffectDisabled()
            .onHover { hovering = $0 }
            .animation(Brand.ease(lit ? 0.18 : 0.14), value: lit)
            .animation(Brand.ease(0.09), value: pressed)
    }
}

/// How a glass button looks in one state (no state of its own).
/// Calls: GlassChrome. Needs: the label view it modifies.
struct GlassLook: ViewModifier {
    let lit: Bool
    let pressed: Bool
    var prominent = false
    var small = false
    @Environment(\.isEnabled) private var enabled
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.colorSchemeContrast) private var contrast

    func body(content: Content) -> some View {
        let on = lit && enabled
        let sharp = on || contrast == .increased
        let still = reduceMotion || !on
        content
            .font(Brand.serif(small ? 13 : 14, .medium))
            .foregroundStyle(prominent ? Brand.paperHi : Brand.ink)
            .lineLimit(1)
            .blur(radius: sharp ? 0 : 0.55)
            .opacity(sharp ? 1 : 0.8)
            .padding(.horizontal, small ? 14 : 18)
            .frame(minHeight: small ? 28 : 34)
            .background(GlassChrome(lit: on, prominent: prominent, solid: reduceTransparency))
            .scaleEffect(still ? 1 : (pressed ? 0.985 : 1.03))
            .offset(y: still || pressed ? 0 : -2)
            .opacity(enabled ? 1 : 0.42)
            .contentShape(Capsule())
    }
}

/// The glass capsule itself: frost, tint, rim, a specular top edge and a shadow that grows when lit.
/// Calls: nothing. Needs: nothing.
struct GlassChrome: View {
    let lit: Bool
    let prominent: Bool
    let solid: Bool

    var body: some View {
        let shape = Capsule()
        ZStack {
            if !prominent && !solid {
                shape.fill(.ultraThinMaterial).opacity(lit ? 0.45 : 1)  // the frost clears in focus
            }
            shape.fill(tint)
            shape.strokeBorder(prominent ? Color.black.opacity(0.55) : Brand.ink.opacity(0.08), lineWidth: 1)
            shape.strokeBorder(LinearGradient(colors: [.white.opacity(prominent ? 0.20 : 0.92), .clear],
                                              startPoint: .top, endPoint: .center), lineWidth: 1)
        }
        .compositingGroup()
        .shadow(color: Brand.ink.opacity(lit ? 0.16 : 0), radius: lit ? 11 : 0, y: lit ? 8 : 0)
        .shadow(color: Brand.ink.opacity(lit ? 0.10 : 0.05), radius: lit ? 3 : 0.5, y: lit ? 2 : 1)
    }

    private var tint: LinearGradient {
        let colors: [Color]
        if prominent {
            colors = [Color(.sRGB, red: 46 / 255, green: 44 / 255, blue: 40 / 255).opacity(lit ? 0.97 : 0.86),
                      Brand.ink.opacity(lit ? 0.95 : 0.80)]
        } else if solid {
            colors = [lit ? .white : Brand.paperHi, Brand.paperHi]
        } else {
            colors = [.white.opacity(lit ? 0.86 : 0.60), .white.opacity(lit ? 0.46 : 0.24)]
        }
        return LinearGradient(colors: colors, startPoint: .top, endPoint: .bottom)
    }
}
