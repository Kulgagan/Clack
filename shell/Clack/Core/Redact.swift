// Redact.swift (ClackCore): takes what is private out of text before it goes into a bug report.
//
// Clack's logs are written without what was said, typed or shown. This is the second lock on that door, and it also covers crash
// reports from macOS, which name the user's folders.
//
// Calls: NSRegularExpression.
// Needs: nothing.
// Used by: App/BugReport.swift, ClackTests/RedactTests.swift.

import Foundation

public enum Redact {
    /// `text` without the user's name, their folders and files, e-mail and web addresses, anything in quotation marks that is not a
    /// program's own path, and long codes. Calls: replace. Needs: the user's short and full name.
    public static func text(_ text: String, user: String, fullName: String = "") -> String {
        var t = replace(#"/Users/[^/\s"':,)]+"#, in: text, with: "~")
        // A file of the user's: names have spaces, so everything up to the end of the quotation or the line goes.
        t = replace(#"~/(Desktop|Documents|Downloads|Movies|Music|Pictures|Library/Mobile Documents|Library/CloudStorage)/[^"'\n]*"#, in: t, with: "~/$1/<file>")
        t = replace(#"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"#, in: t, with: "<email>")
        t = replace(#"\b(https?|wss?|file)://(?!127\.0\.0\.1|localhost|huggingface\.co)[^\s"'<>)]+"#, in: t, with: "$1://<address>")
        t = replace(#"(token=|Bearer )[^\s"'&]+"#, in: t, with: "$1<code>")
        t = replace(#"“[^”\n]*”"#, in: t, with: "“<text>”")
        t = replace(#""(?![~/])(?![\w.\-]*")[^"\n]*""#, in: t, with: "\"<text>\"")
        t = replace(#"'(?![~/])(?![\w.\-]*')(?<=[\s:=(\[]')[^'\n]*'"#, in: t, with: "'<text>'")
        t = replace(#"\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{28,}\b"#, in: t, with: "<code>")
        let names = ([user, fullName] + fullName.split(separator: " ").map(String.init)).filter { $0.count > 2 }
        for n in names.sorted(by: { $0.count > $1.count }) {
            t = replace(#"(?i)(?<![A-Za-z])"# + NSRegularExpression.escapedPattern(for: n) + "(?![A-Za-z])", in: t, with: "<user>")
        }
        return t
    }

    /// One line of turns.jsonl with its numbers and yes/no only; words stay out, but for the few that name Clack's own parts.
    /// Calls: JSONSerialization.
    public static func numbers(_ line: String) -> String? {
        guard let o = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any] else { return nil }
        let known: Set<String> = ["mode", "profile", "engine", "model", "guard"]
        let kept = o.filter { k, v in known.contains(k) || v is NSNumber || (v as? [Any])?.allSatisfy { $0 is NSNumber } == true }
        guard let d = try? JSONSerialization.data(withJSONObject: kept, options: [.sortedKeys]) else { return nil }
        return String(decoding: d, as: UTF8.self)
    }

    private static func replace(_ pattern: String, in s: String, with r: String) -> String {
        guard let re = try? NSRegularExpression(pattern: pattern) else { return s }
        return re.stringByReplacingMatches(in: s, range: NSRange(s.startIndex..., in: s), withTemplate: r)
    }
}
