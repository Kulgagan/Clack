// JobPanel.swift: an agent job's status card (job.update).
//
// Calls: AppKit (NSTextField, NSButton), NonActivatingPanel.hudBackground.
// Needs: job updates from the brain (brain/clack_brain/agents/loop.py).
// Used by: Overlay/OverlayManager.swift (job; Stop / Retry / follow-up go back as job.control).

import AppKit
import ClackCore

// MARK: - Agent job status card (Phase 6, BUILD.md 17.1)

/// Agent job card (job.update): state, last steps, result, Stop/Retry button, follow-up field.
/// Calls: NSTextField, NSButton. Needs: job updates from the brain.
final class JobPanel: NonActivatingPanel, NSTextFieldDelegate {
    let jobId: String
    var onControl: ((String, String, String) -> Void)?  // job_id, action, text
    private let titleLabel = NSTextField(labelWithString: "")
    private let steps = NSTextField(wrappingLabelWithString: "")
    private let followUp = NSTextField()
    private let stopButton: NSButton

    /// Build the card. Calls: NSVisualEffectView, NSTextField, NSButton. Needs: the job id.
    init(jobId: String) {
        self.jobId = jobId
        stopButton = NSButton(title: "Stop", target: nil, action: nil)
        super.init(rect: NSRect(x: 0, y: 0, width: 340, height: 200))
        let bg = Self.hudBackground(cornerRadius: 12)
        contentView = bg
        titleLabel.font = NSFont.systemFont(ofSize: 13, weight: .semibold)
        titleLabel.frame = NSRect(x: 14, y: 168, width: 250, height: 20)
        steps.font = NSFont.systemFont(ofSize: 12)
        steps.textColor = .secondaryLabelColor
        steps.frame = NSRect(x: 14, y: 46, width: 312, height: 118)
        steps.maximumNumberOfLines = 8
        followUp.placeholderString = "Follow up..."
        followUp.frame = NSRect(x: 14, y: 12, width: 240, height: 24)
        followUp.delegate = self
        stopButton.target = self
        stopButton.action = #selector(stop)
        stopButton.bezelStyle = .rounded
        stopButton.frame = NSRect(x: 262, y: 10, width: 66, height: 28)
        [titleLabel, steps, followUp, stopButton].forEach { bg.addSubview($0) }
    }

    /// Takes focus for the follow-up field. Calls: nothing. Needs: nothing.
    override var canBecomeKey: Bool { true }

    /// Stop button -> job.control stop. Calls: onControl. Needs: nothing.
    @objc private func stop() { onControl?(jobId, "stop", "") }

    /// Enter in the follow-up field -> job.control follow_up. Calls: onControl. Needs: nothing.
    func control(_ control: NSControl, textView: NSTextView, doCommandBy sel: Selector) -> Bool {
        if sel == #selector(NSResponder.insertNewline(_:)) {
            let t = followUp.stringValue.trimmingCharacters(in: .whitespaces)
            if !t.isEmpty { onControl?(jobId, "follow_up", t); followUp.stringValue = "" }
            return true
        }
        return false
    }

    /// Show state, last 7 steps and result; Stop becomes Retry after failure; appears bottom-right. Calls: setFrameOrigin. Needs: a JobUpdate.
    func update(_ u: JobUpdate) {
        let stateText = ["running": "Working on", "waiting": "Waiting", "done": "Done", "failed": "Failed", "stopped": "Stopped", "queued": "Queued"][u.state] ?? u.state
        titleLabel.stringValue = "\(stateText): \(u.title)"
        var lines = u.steps.suffix(7).map { "- \($0)" }
        if let r = u.result, !r.isEmpty { lines.append(r) }
        steps.stringValue = lines.joined(separator: "\n")
        stopButton.title = (u.state == "failed" || u.state == "stopped") ? "Retry" : "Stop"
        stopButton.action = (u.state == "failed" || u.state == "stopped") ? #selector(retry) : #selector(stop)
        if !isVisible, let s = NSScreen.main {
            let f = s.visibleFrame
            setFrameOrigin(NSPoint(x: f.maxX - frame.width - 24, y: f.minY + 24))
            orderFrontRegardless()
        }
    }

    /// Retry button -> job.control retry. Calls: onControl. Needs: nothing.
    @objc private func retry() { onControl?(jobId, "retry", "") }
}
