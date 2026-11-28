// StartupCard.swift: "Getting Clack ready", the setup, model download and load steps, for the first window.
//
// Calls: SwiftUI (Canvas, TimelineView), Brand (paper, ink, serif), BuddyCursorView (the arrow's
//     geometry and spinner timing), ModelsProgress / ModelStep / HexColor (ClackCore).
// Needs: a StartupStatus that AppDelegate fills from BrainProcess.onSetup / onSetupFailed (the
//     downloadable app's Engine row, before the brain runs) and models.progress messages
//     (TurnController.onProgress).
// Used by: App/Onboarding.swift (top of the first window); App/AppDelegate.swift owns the StartupStatus.

import AppKit
import ClackCore
import SwiftUI

/// What the first window knows about getting ready: the downloadable app's own setup (the Engine row,
/// nil when there was nothing to set up), the latest models.progress (nil until the brain has
/// connected) and Clack's color, which the arrow takes on once everything is ready.
final class StartupStatus: ObservableObject {
    @Published var setup: ModelStep?
    @Published var setupSummary = ""
    @Published var setupError: String?
    @Published var progress: ModelsProgress?
    @Published var accent: HexColor = .clack
}

/// A card with the buddy's arrow (spinning round its outline while loading), a headline, the current
/// step in words, and one row per step (the Engine, then each model) with its state and a download
/// bar. Collapses to one line when ready.
/// Calls: ArrowSpinner, StepRow, Hairline. Needs: a StartupStatus.
struct StartupCard: View {
    @ObservedObject var status: StartupStatus

    var body: some View {
        let p = status.progress
        let setupFailed = status.setupError != nil
        let failed = setupFailed || p?.error != nil
        let ready = p?.ready == true && !failed
        let steps = (status.setup.map { [$0] } ?? []) + (p?.steps ?? [])
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .center, spacing: 14) {
                ArrowSpinner(phase: failed ? .failed : ready ? .ready : .loading, accent: status.accent)
                    .frame(width: 30, height: 30)
                VStack(alignment: .leading, spacing: 3) {
                    Text(setupFailed ? "Clack could not finish setting up" : failed ? "Clack could not load its models"
                         : ready ? "Clack is ready" : "Getting Clack ready")
                        .font(Brand.serif(17, .medium)).foregroundStyle(Brand.ink)
                    Text(subtitle(p, ready: ready))
                        .font(Brand.sans(12.5)).foregroundStyle(failed ? Brand.bad : Brand.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
            }
            .accessibilityElement(children: .combine)
            if !steps.isEmpty, !ready {
                VStack(spacing: 0) {
                    ForEach(steps) { StepRow(step: $0) }
                }
                .padding(.top, 14)
                .overlay(alignment: .top) { Hairline().padding(.top, 14) }
                .transition(.opacity)
            }
        }
        .padding(.horizontal, 18).padding(.vertical, 16)
        .background(RoundedRectangle(cornerRadius: 14).fill(Brand.paperHi.opacity(0.85)))
        .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(Brand.ruleStrong))
        .animation(Brand.ease(0.3), value: ready)
    }

    /// The line under the headline. Errors come as whole sentences that say what to do (the brain's,
    /// or BrainProcess's for the setup). Calls: nothing. Needs: the progress (nil before the brain connects).
    private func subtitle(_ p: ModelsProgress?, ready: Bool) -> String {
        if let e = status.setupError { return e }
        let wait = "\u{2026} You can set things up below while you wait."
        guard let p else {
            return status.setup == nil ? "Starting\u{2026}" : status.setupSummary + wait + " This only happens the first time."
        }
        if let e = p.error { return e }
        if ready { return "Hold Control+Option and talk." }
        return (p.summary.isEmpty ? "Starting" : p.summary) + wait
    }
}

/// One step: its name and what it is, then Waiting, a download bar with a percentage, Installing,
/// Loading, Ready or Failed.
/// Calls: ByteCountFormatter, DownloadBar, Hairline. Needs: a ModelStep.
struct StepRow: View {
    let step: ModelStep

    var body: some View {
        HStack(alignment: .center, spacing: 16) {
            VStack(alignment: .leading, spacing: 2) {
                Text(step.label).font(Brand.serif(14.5)).foregroundStyle(Brand.ink)
                Text(detail).font(.system(size: 11, design: .monospaced)).foregroundStyle(Brand.muted).lineLimit(1)
            }
            Spacer(minLength: 12)
            trailing
        }
        .padding(.vertical, 9)
        .overlay(alignment: .bottom) { Hairline() }
        .accessibilityElement(children: .combine)
    }

    /// The model file, plus the bytes so far while downloading. Calls: bytes. Needs: nothing.
    private var detail: String {
        guard step.state == "downloading", let done = step.doneBytes else { return step.detail }
        let got = Self.bytes(done)
        return step.detail + " \u{00B7} " + (step.totalBytes.map { "\(got) of \(Self.bytes($0))" } ?? got)
    }

    @ViewBuilder private var trailing: some View {
        switch step.state {
        case "downloading":
            HStack(spacing: 10) {
                if let f = step.fraction {
                    DownloadBar(fraction: f)
                    Text("\(min(99, Int(f * 100)))%").font(.system(size: 11.5, weight: .medium, design: .monospaced))
                        .foregroundStyle(Brand.ink2).frame(width: 34, alignment: .trailing)
                } else {
                    Text("Downloading").font(Brand.sans(12)).foregroundStyle(Brand.ink2)
                }
            }
        case "loading":
            Text("Loading\u{2026}").font(Brand.sans(12)).foregroundStyle(Brand.ink2)
        case "installing":
            Text("Installing\u{2026}").font(Brand.sans(12)).foregroundStyle(Brand.ink2)
        case "ready":
            Label("Ready", systemImage: "checkmark.circle.fill").labelStyle(StateLabel(tint: Brand.ok))
        case "failed":
            Label("Failed", systemImage: "exclamationmark.circle.fill").labelStyle(StateLabel(tint: Brand.bad))
        default:
            Text("Waiting").font(Brand.sans(12)).foregroundStyle(Brand.muted)
        }
    }

    /// "1.2 GB". Calls: ByteCountFormatter. Needs: nothing.
    static func bytes(_ n: Int) -> String { ByteCountFormatter.string(fromByteCount: Int64(n), countStyle: .file) }
}

/// Icon in a state color, then the word in muted text. Calls: nothing. Needs: nothing.
struct StateLabel: LabelStyle {
    let tint: Color
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 6) {
            configuration.icon.font(.system(size: 13)).foregroundStyle(tint)
            configuration.title.font(Brand.sans(12)).foregroundStyle(Brand.muted)
        }
    }
}

/// A thin ink bar on a faint track. Calls: nothing. Needs: a fraction 0...1.
struct DownloadBar: View {
    let fraction: Double
    var body: some View {
        ZStack(alignment: .leading) {
            Capsule().fill(Brand.ink.opacity(0.10))
            Capsule().fill(Brand.ink).frame(width: max(4, 96 * fraction))
        }
        .frame(width: 96, height: 4)
        .animation(.linear(duration: 0.45), value: fraction)
        .accessibilityHidden(true)
    }
}

/// The buddy's arrow at icon size, drawn like the on-screen buddy. Loading: dull grey, its outline
/// dimmed to a track with a bright stroke and a softer tail running clockwise round it. Ready: Clack's
/// color with a soft glow. Failed: red. Reduce Motion keeps it still.
/// Calls: Canvas, TimelineView, BuddyCursorView.arrow / perimeter / tailLength / headLength / lap. Needs: nothing.
struct ArrowSpinner: View {
    enum Phase { case loading, ready, failed }
    var phase: Phase
    var accent: HexColor
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        TimelineView(.animation(paused: phase != .loading || reduceMotion)) { ctx in
            Canvas { g, size in draw(&g, size, ctx.date.timeIntervalSinceReferenceDate) }
        }
        .accessibilityHidden(true)
    }

    /// Draw one frame at time t. Calls: GraphicsContext. Needs: the canvas size.
    private func draw(_ g: inout GraphicsContext, _ size: CGSize, _ t: TimeInterval) {
        let s = min(size.width, size.height) / 21  // the 18 pt arrow plus room for its stroke and glow
        let move = CGAffineTransform(translationX: (size.width - 17 * s) / 2, y: (size.height - 17 * s) / 2).scaledBy(x: s, y: s)
        let arrow = Path { $0.addLines(BuddyCursorView.arrow); $0.closeSubpath() }.applying(move)
        let line = StrokeStyle(lineWidth: 1.5 * s, lineJoin: .round)
        switch phase {
        case .loading:
            g.drawLayer { l in
                l.addFilter(.shadow(color: .black.opacity(0.25), radius: 1.5 * s, y: 0.5 * s))
                l.fill(arrow, with: .color(Color(nsColor: .systemGray).opacity(0.85)))
            }
            g.stroke(arrow, with: .color(.white.opacity(reduceMotion ? 0.9 : 0.4)), style: line)
            guard !reduceMotion else { return }
            let L = BuddyCursorView.perimeter * s, tail = BuddyCursorView.tailLength * s, head = BuddyCursorView.headLength * s
            let lap = BuddyCursorView.lap
            let phase = L * (1 - (t.truncatingRemainder(dividingBy: lap)) / lap)  // falls each lap: moves clockwise
            g.stroke(arrow, with: .color(.white.opacity(0.5)),
                     style: StrokeStyle(lineWidth: 1.75 * s, lineCap: .round, lineJoin: .round, dash: [tail, L - tail], dashPhase: phase))
            g.stroke(arrow, with: .color(.white),
                     style: StrokeStyle(lineWidth: 2 * s, lineCap: .round, lineJoin: .round, dash: [head, L - head], dashPhase: phase + L - (tail - head)))
        case .ready, .failed:
            let c = phase == .ready ? Color(.sRGB, red: accent.red, green: accent.green, blue: accent.blue) : Brand.bad
            g.drawLayer { l in
                l.addFilter(.shadow(color: c.opacity(phase == .ready ? 0.9 : 0), radius: 4 * s))
                l.addFilter(.shadow(color: .black.opacity(0.2), radius: 1.5 * s, y: 0.5 * s))
                l.fill(arrow, with: .color(c))
            }
            g.stroke(arrow, with: .color(.white.opacity(0.9)), style: line)
        }
    }
}
