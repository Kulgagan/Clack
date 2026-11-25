// PromptPanel.swift: an agent permission prompt (permission.request).
//
// Calls: AppKit (NSTextField, NSButton), NonActivatingPanel.hudBackground, Displays.primaryHeight.
// Needs: the request from the brain (brain/clack_brain/agents/loop.py).
// Used by: App/TurnController.swift (showPrompt; the decision goes back as permission.response).

import AppKit
import ClackCore

// MARK: - Permission prompt (Phase 6, BUILD.md 17.3)

/// Agent permission prompt (permission.request): Allow once / Always allow / Not now.
/// Calls: NSButton actions. Needs: request id, title, detail; allowAlways is false for destructive actions.
final class PromptPanel: NonActivatingPanel {
    let requestId: String
    var onDecision: ((String) -> Void)?

    /// Build the prompt and its buttons (Allow once is the default). Calls: NSTextField, NSButton. Needs: the request fields.
    init(requestId: String, title: String, detail: String, allowAlways: Bool) {
        self.requestId = requestId
        super.init(rect: NSRect(x: 0, y: 0, width: 380, height: 150), closable: false)
        let bg = Self.hudBackground(cornerRadius: 12)
        contentView = bg
        let t = NSTextField(labelWithString: title)
        t.font = NSFont.systemFont(ofSize: 14, weight: .semibold)
        t.frame = NSRect(x: 16, y: 112, width: 348, height: 22)
        let d = NSTextField(wrappingLabelWithString: detail)
        d.font = NSFont.systemFont(ofSize: 12)
        d.frame = NSRect(x: 16, y: 50, width: 348, height: 58)
        d.maximumNumberOfLines = 4
        bg.addSubview(t)
        bg.addSubview(d)
        var x: CGFloat = 380 - 16
        /// Add one decision button right-to-left. Calls: NSButton. Needs: nothing.
        func add(_ title: String, _ decision: String, key: String = "") {
            let b = NSButton(title: title, target: self, action: #selector(tap(_:)))
            b.identifier = NSUserInterfaceItemIdentifier(decision)
            b.bezelStyle = .rounded
            b.keyEquivalent = key
            b.sizeToFit()
            x -= b.frame.width
            b.frame.origin = NSPoint(x: x, y: 12)
            x -= 8
            bg.addSubview(b)
        }
        add("Allow once", "once", key: "\r")
        if allowAlways { add("Always allow", "always") }
        add("Not now", "deny")
    }

    /// A button was pressed: report its decision and hide. Calls: onDecision. Needs: nothing.
    @objc private func tap(_ sender: NSButton) {
        onDecision?(sender.identifier?.rawValue ?? "deny")
        orderOut(nil)
    }

    /// Show at the display's top-right. Calls: CGDisplayBounds, orderFrontRegardless. Needs: the display.
    func present(onDisplay d: DisplayGeometry?) {
        let primaryH = Displays.primaryHeight
        if let d {
            setFrameOrigin(NSPoint(x: d.x + d.width - frame.width - 24, y: primaryH - (d.y + 50) - frame.height))
        }
        orderFrontRegardless()
    }
}
