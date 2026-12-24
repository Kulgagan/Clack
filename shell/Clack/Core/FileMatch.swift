// FileMatch.swift (ClackCore): which file some spoken words mean, and safe names for renaming and copying.
//
// Calls: Foundation (path handling) only.
// Needs: file names; the files come from Control/DirectFiles.swift.
// Used by: Control/DirectFiles.swift, Control/DirectActions.swift (reminders and events by title), ClackTests/FileMatchTests.swift.

import Foundation

/// Names as they are said against names as they are written. Pure, unit tested. Calls: nothing.
public enum FileMatch {
    /// Lower-case words of a name: "Tax_Return-2026.pdf" -> ["tax", "return", "2026", "pdf"]. Calls: nothing.
    static func words(_ s: String) -> [String] {
        s.lowercased().split { !$0.isLetter && !$0.isNumber }.map(String.init)
    }

    /// How well a name fits what was said: 4 the same name, 3 the same without its ending, 2 it starts with it, 1 it has all of
    /// its words, 0 not at all. Calls: words.
    public static func score(_ name: String, said: String) -> Int {
        let n = name.lowercased(), s = said.lowercased().trimmingCharacters(in: .whitespaces)
        if n == s { return 4 }
        let stem = (n as NSString).deletingPathExtension
        let (a, b, w) = (words(stem), words(s), words(n))
        guard !b.isEmpty else { return 0 }
        if stem == s || a == b || w == b { return 3 }
        if a.count > b.count, Array(a.prefix(b.count)) == b { return 2 }
        return b.allSatisfy { x in w.contains { $0 == x || (x.count >= 4 && $0.hasPrefix(x)) } } ? 1 : 0
    }

    /// The best of several names: one index when one is clearly meant, several when they fit equally well, none when nothing does.
    /// Calls: score.
    public static func best(_ names: [String], said: String) -> [Int] {
        let scores = names.map { score($0, said: said) }
        guard let top = scores.max(), top > 0 else { return [] }
        return scores.indices.filter { scores[$0] == top }
    }

    /// The new name with the old ending, unless it was said with one: ("a.pdf", "March invoice") -> "March invoice.pdf". Characters a
    /// name cannot have become a dash. Calls: nothing.
    public static func renamed(_ old: String, to new: String, isFolder: Bool) -> String {
        let clean = new.replacingOccurrences(of: "/", with: "-").replacingOccurrences(of: ":", with: "-").trimmingCharacters(in: .whitespaces)
        let ending = (old as NSString).pathExtension, said = (clean as NSString).pathExtension
        // "v1.2" or "Dr. Lee" is no ending: one is up to five letters or digits without a space, and starts with a letter (or is mp3, mp4, 7z)
        let hasOne = !said.isEmpty && said.count <= 5 && !said.contains(" ") && (said.first!.isLetter || said == "7z")
        return isFolder || ending.isEmpty || hasOne ? clean : "\(clean).\(ending)"
    }

    /// A free name for a copy: "a.pdf" -> "a copy.pdf", "a copy 2.pdf", as the Finder does. Calls: nothing.
    public static func copyName(of name: String, taken: (String) -> Bool) -> String {
        let stem = (name as NSString).deletingPathExtension, ending = (name as NSString).pathExtension
        for n in 1... {
            let candidate = "\(stem) copy\(n > 1 ? " \(n)" : "")" + (ending.isEmpty ? "" : ".\(ending)")
            if !taken(candidate) { return candidate }
        }
        return name  // never reached
    }
}
