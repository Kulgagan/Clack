// TextBoxPanel.swift: the typed-question box (double-tap Control).
//
// Calls: AppKit (NSTextField delegate), NonActivatingPanel.hudBackground, Displays.primaryHeight.
// Needs: nothing.
// Used by: App/TurnController.swift (openTypedBox; submit and cancel end the typed turn).

import AppKit
import ClackCore

// MARK: - Typed question box (BUILD.md 13.1, double-tap Control)

/// Typed question box (double-tap Control): Enter submits, Esc cancels.
/// Calls: NSTextField delegate. Needs: nothing.
final class TextBoxPanel: NonActivatingPanel, NSTextFieldDelegate {
    let field = NSTextField()
    var onSubmit: ((String) -> Void)?
    var onCancel: (() -> Void)?

    /// Build the box. Calls: NSVisualEffectView, NSTextField. Needs: nothing.
    init() {
        super.init(rect: NSRect(x: 0, y: 0, width: 520, height: 56), closable: false)
        let bg = Self.hudBackground(cornerRadius: 14)
        contentView = bg
        field.placeholderString = "Ask Clack about your screen..."
        field.font = NSFont.systemFont(ofSize: 17)
        field.isBordered = false
        field.drawsBackground = false
        field.focusRingType = .none
        field.delegate = self
        field.frame = NSRect(x: 16, y: 14, width: 488, height: 28)
        bg.addSubview(field)
    }

    /// Takes focus while typing. Calls: nothing. Needs: nothing.
    override var canBecomeKey: Bool { true }

    /// Show centered near the top third of the display and focus the field. Calls: makeKeyAndOrderFront. Needs: the turn's display.
    func present(onDisplay d: DisplayGeometry?) {
        field.stringValue = ""
        let primaryH = Displays.primaryHeight
        if let d {
            let gx = d.x + (d.width - frame.width) / 2, gy = d.y + d.height * 0.28
            setFrameOrigin(NSPoint(x: gx, y: primaryH - gy - frame.height))
        }
        makeKeyAndOrderFront(nil)
        makeFirstResponder(field)
    }

    /// Enter -> onSubmit (or onCancel if empty); Esc -> onCancel. Calls: onSubmit, onCancel. Needs: nothing.
    func control(_ control: NSControl, textView: NSTextView, doCommandBy sel: Selector) -> Bool {
        if sel == #selector(NSResponder.insertNewline(_:)) {
            let t = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            orderOut(nil)
            if t.isEmpty { onCancel?() } else { onSubmit?(t) }
            return true
        }
        if sel == #selector(NSResponder.cancelOperation(_:)) {
            orderOut(nil)
            onCancel?()
            return true
        }
        return false
    }
}
