// CaptionPager.swift: split a spoken sentence into caption pages and follow the voice through them.
//
// Calls: Foundation only (text width comes in as a closure, so this stays pure and testable).
// Needs: the caption's words and, when there is a voice, when each word starts (speech.sentence_start
//     word_ms, from Kokoro's timings in brain/clack_brain/tts/edges.py).
// Used by: Overlay/CaptionView.swift; ClackTests/CoreTests.swift.

import Foundation

/// Pages for long captions (no more "..."): at most `maxLines` lines each, filled greedily like the
/// text field wraps, and broken after punctuation when that keeps the page at least 55% full, so a
/// page ends where the voice pauses. Timing: a page shows from its first word's start, and words
/// light up as they are said.
public enum CaptionPager {
    /// Word indices of each page. Calls: measure. Needs: the words, the line width, the width of a
    /// space and a text-width function in the caption's font.
    public static func pages(words: [String], maxWidth: Double, maxLines: Int = 2, space: Double,
                             measure: (String) -> Double) -> [Range<Int>] {
        guard !words.isEmpty else { return [] }
        let widths = words.map(measure)
        /// How many words from `start` fit in maxLines lines. Calls: nothing.
        func fit(from start: Int) -> Int {
            var lines = 1, line = 0.0, n = 0
            for i in start..<words.count {
                let w = widths[i]
                let add = line == 0 ? w : space + w
                if line > 0 && line + add > maxWidth {
                    lines += 1
                    if lines > maxLines { break }
                    line = w
                } else {
                    line += add
                }
                n += 1
            }
            return max(1, n)
        }
        var out: [Range<Int>] = []
        var start = 0
        while start < words.count {
            var n = fit(from: start)
            if start + n < words.count {  // not the last page: prefer to end after punctuation
                let minKeep = Int((Double(n) * 0.55).rounded(.up))
                if let k = (start + minKeep - 1..<start + n - 1).reversed().first(where: { endsPhrase(words[$0]) }) {
                    n = k - start + 1
                }
            }
            out.append(start..<start + n)
            start += n
        }
        // a last page of one or two words goes back on the page before if it still fits there
        if out.count >= 2, out[out.count - 1].count <= 2 {
            let prev = out[out.count - 2], last = out[out.count - 1]
            if fit(from: prev.lowerBound) >= prev.count + last.count {
                out.removeLast(2)
                out.append(prev.lowerBound..<last.upperBound)
            }
        }
        return out
    }

    /// Does this word end a phrase (a good place to turn the page)? Calls: nothing.
    public static func endsPhrase(_ w: String) -> Bool {
        guard let c = w.trimmingCharacters(in: CharacterSet(charactersIn: "\"')]")).last else { return false }
        return ",.;:!?…".contains(c)
    }

    /// Word start times when the brain sent none (no voice, or timing failed): the duration, or a
    /// reading pace, shared by word length with a little extra for a word that ends a phrase.
    /// Calls: endsPhrase. Needs: the words and, if known, the audio's duration in ms.
    public static func estimatedMarks(words: [String], durationMs: Int?) -> [Int] {
        let weights = words.map { Double($0.count + 2) + (endsPhrase($0) ? 6 : 0) }
        let total = weights.reduce(0, +)
        let dur = Double(durationMs ?? Int(Double(words.count) * 380))
        var t = 0.0
        return weights.map { w in defer { t += dur * w / max(total, 1) }; return Int(t) }
    }

    /// Where the voice is `ms` into the sentence: the page to show and how many words have been
    /// said (a word counts from slightly before it starts, so it never lags the voice).
    /// Calls: nothing. Needs: the marks (one per word) and the pages.
    public static func position(at ms: Int, marks: [Int], pages: [Range<Int>], lead: Int = 60) -> (page: Int, spoken: Int) {
        let spoken = marks.firstIndex(where: { $0 > ms + lead }) ?? marks.count
        let page = pages.lastIndex(where: { $0.lowerBound < max(spoken, 1) }) ?? 0
        return (page, spoken)
    }
}
