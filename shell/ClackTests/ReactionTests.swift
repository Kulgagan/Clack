import Foundation
import Testing
@testable import ClackCore

/// Core/Reaction.swift against protocol/traces/reaction.json, the samples bench/reaction.py plays too.
@Suite struct ReactionTests {
    struct Traces: Decodable {
        struct Sample: Decodable { var t: Double; var tiles: Int; var near: Bool; var moving: Int; var signs: [String]; var loading: Bool; var met: Bool? }
        struct Case: Decodable { var name: String; var limits: [String: JSONValue]; var samples: [Sample]; var outcome: String; var at: Double }
        struct Step: Decodable { var t: Double; var changed: [Int] }
        struct Moves: Decodable { var name: String; var before: [Int]; var samples: [Step]; var moving: [[Int]] }
        var judge: [Case]
        var restless: [Moves]
    }

    static let traces: Traces = {
        let f = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("protocol/traces/reaction.json")
        return try! JSONDecoder().decode(Traces.self, from: Data(contentsOf: f))
    }()

    /// The real run of 2026-12-24: a switch on a page that takes 1.2 s was "confirmed" after 1 ms, and pressed again.
    @Test func whatCouldNotBeReadIsNoChange() {
        #expect(ScreenFacts.toggled(from: nil, to: "0") == nil)
        #expect(ScreenFacts.toggled(from: "0", to: nil) == nil)
        #expect(ScreenFacts.toggled(from: "", to: "0") == nil)
        #expect(ScreenFacts.toggled(from: "0", to: "") == nil)
        #expect(ScreenFacts.toggled(from: "0", to: "0") == false)
        #expect(ScreenFacts.toggled(from: "0", to: "1") == true)
        var busy = ScreenFacts(pid: 7), there = ScreenFacts(pid: 7)
        busy.busy = true
        (there.title, there.focus, there.pageAddress) = ("Inbox", [1, 2, 3, 4], "https://example.com")
        #expect(there.differs(from: busy).isEmpty && busy.differs(from: there).isEmpty)
        #expect(there.anotherPage(than: busy) == nil && busy.anotherPage(than: there) == false)
        var next = there
        (next.title, next.focus) = ("Sent", [])
        #expect(next.differs(from: there) == ["title", "focus"] && next.anotherPage(than: there) == true)
        #expect(there.differs(from: there).isEmpty && ScreenFacts(pid: 8).differs(from: busy) == ["app"])
    }

    @Test func everyTraceEndsAsWritten() {
        #expect(Self.traces.judge.count >= 11)
        for c in Self.traces.judge {
            var limits = ReactionLimits()
            for (k, v) in c.limits {
                if k == "rest" { limits.rest = v.boolValue ?? false } else { Issue.record("unknown limit \(k) in \(c.name)") }
            }
            var judge = ReactionJudge(limits)
            var got: (String, Double)?
            for s in c.samples {
                if let o = judge.add(ReactionSample(t: s.t, tiles: s.tiles, near: s.near, moving: s.moving, signs: s.signs, loading: s.loading, met: s.met)) {
                    got = (o.rawValue, s.t)
                    break
                }
            }
            #expect(got?.0 == c.outcome && got?.1 == c.at, "\(c.name): \(String(describing: got))")
        }
    }

    @Test func whatAlwaysMovesIsLeftOut() {
        for c in Self.traces.restless {
            var r = RestlessTiles()
            r.before(Set(c.before))
            #expect(c.samples.map { r.seen(Set($0.changed), at: $0.t).sorted() } == c.moving, "\(c.name)")
        }
    }
}
