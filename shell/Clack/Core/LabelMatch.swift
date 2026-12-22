// LabelMatch.swift (ClackCore): is this still the control Clack meant to click?
//
// Calls: nothing (pure, unit tested).
// Needs: nothing.
// Used by: Control/DriveSession.swift (checks a control's label again right before every click, and finds it
//     again when the window moved), Control/AppMenus.swift (menu titles).

import Foundation

/// Comparing the label the brain chose with what is on screen now. Calls: nothing. Needs: nothing.
public enum LabelMatch {
    /// Lower-case letters, digits and single spaces: "Export as PDF…" -> "export as pdf". Calls: nothing.
    public static func key(_ s: String) -> String {
        s.lowercased().map { $0.isLetter || $0.isNumber ? $0 : " " }.reduce(into: "") { out, c in
            if c != " " || (out.last != nil && out.last != " ") { out.append(c) }
        }.trimmingCharacters(in: .whitespaces)
    }

    /// The same label: equal, one the start of the other (labels are cut at 60 characters, and counts like
    /// "Inbox (12)" change), or nearly equal (text read off the screen can have a wrong letter).
    /// Calls: key, distance.
    public static func same(_ a: String, _ b: String) -> Bool {
        let (x, y) = (key(a), key(b))
        if x == y { return true }
        guard !x.isEmpty, !y.isEmpty else { return false }
        let (short, long) = x.count <= y.count ? (x, y) : (y, x)
        if long.hasPrefix(short), short.count >= 20 || (short.count >= 3 && !long.dropFirst(short.count).contains { $0.isLetter }) { return true }
        if short.count >= 5, distance(x, y) * 6 <= long.count { return true }
        return false
    }

    /// Edit distance. Calls: nothing. Needs: short strings (labels).
    static func distance(_ a: String, _ b: String) -> Int {
        let (s, t) = (Array(a), Array(b))
        if s.isEmpty || t.isEmpty { return max(s.count, t.count) }
        var row = Array(0...t.count)
        for i in 1...s.count {
            var diag = row[0]
            row[0] = i
            for j in 1...t.count {
                let up = row[j]
                row[j] = min(row[j] + 1, row[j - 1] + 1, diag + (s[i - 1] == t[j - 1] ? 0 : 1))
                diag = up
            }
        }
        return row[t.count]
    }
}
