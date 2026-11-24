import ApplicationServices
import Foundation

/// After a dictation insert, watch the element's value for 20 s (every 750 ms)
/// and report when the inserted span changes (BUILD.md 15.6).
final class EditWatcher {
    private var timer: Timer?
    private var deadline = Date()

    func watch(element: AXUIElement?, inserted: String, start: Int?, onEdit: @escaping (_ inserted: String, _ now: String) -> Void) {
        stop()
        guard let el = element ?? AX.focusedElement() else { return }
        let value = AX.string(el, kAXValueAttribute as String)
        guard !value.isEmpty, let range = value.range(of: inserted, options: .backwards) else { return }
        // context around the inserted span
        let before = String(value[value.startIndex..<range.lowerBound].suffix(24))
        let after = String(value[range.upperBound...].prefix(24))
        var lastReported = inserted
        deadline = Date().addingTimeInterval(20)
        timer = Timer.scheduledTimer(withTimeInterval: 0.75, repeats: true) { [weak self] t in
            guard let self else { t.invalidate(); return }
            if Date() > self.deadline { self.stop(); return }
            let now = AX.string(el, kAXValueAttribute as String)
            guard let span = Self.span(in: now, before: before, after: after) else { return }
            if span != lastReported && !span.isEmpty && span.count < inserted.count * 3 + 20 {
                lastReported = span
                onEdit(inserted, span)
            }
        }
    }

    func stop() {
        timer?.invalidate()
        timer = nil
    }

    /// The text between the `before` and `after` context strings.
    static func span(in value: String, before: String, after: String) -> String? {
        let startIdx: String.Index
        if before.isEmpty { startIdx = value.startIndex }
        else if let r = value.range(of: before) { startIdx = r.upperBound }
        else { return nil }
        let endIdx: String.Index
        if after.isEmpty { endIdx = value.endIndex }
        else if let r = value.range(of: after, range: startIdx..<value.endIndex) { endIdx = r.lowerBound }
        else { return nil }
        return String(value[startIdx..<endIdx])
    }
}
