import Foundation
import Testing
@testable import ClackCore

struct RedactTests {
    private func clean(_ s: String) -> String { Redact.text(s, user: "priyam", fullName: "Priya Mehta") }

    @Test(arguments: [
        ("opened /Users/priyam/Documents/March invoice.pdf", ["March", "invoice", "priyam"]),
        ("mail from sam.lee@example.com about it", ["sam.lee", "example.com"]),
        ("goal: \"remind me to call mom at 5\"", ["mom", "remind"]),
        ("label “Pay Dr. Shah 400” pressed", ["Shah", "400"]),
        ("GET https://bank.example/account?id=77 failed", ["bank.example", "77"]),
        ("ws://127.0.0.1:52011/ws?token=Zx81kQ-22 refused", ["Zx81kQ"]),
        ("Mehta's Mac, Priya, PRIYAM", ["Mehta", "Priya", "PRIYAM"]),
        ("key 9f8e7d6c5b4a39281706f5e4d3c2b1a0ff", ["9f8e7d6c"]),
    ])
    func whatIsPrivateIsGone(line: String, secrets: [String]) {
        let out = clean(line)
        for s in secrets { #expect(!out.localizedCaseInsensitiveContains(s), "\(out)") }
    }

    @Test func whatHelpsStays() {
        let trace = "  File \"/Users/priyam/Library/Application Support/Clack/env/lib/turn.py\", line 1150, in _act\nValueError: bad index 7\n2026-12-22 20:08:42,691 INFO clack_brain.turn: act: 3 steps"
        let out = clean(trace)
        #expect(out.contains("Clack/env/lib/turn.py\", line 1150, in _act") && out.contains("ValueError: bad index 7") && out.contains("act: 3 steps") && !out.contains("priyam"))
        #expect(clean("connected to http://127.0.0.1:52011") == "connected to http://127.0.0.1:52011")
        #expect(clean("KeyError: 'frame_w'") == "KeyError: 'frame_w'")
    }

    @Test func aTurnIsNumbersOnly() throws {
        let line = #"{"mode":"talk","t_done":812.5,"act":true,"action_planned":"open Priya's file","act_model_s":[1.2,0.8],"turn_id":"abc"}"#
        let out = try #require(Redact.numbers(line))
        let kept = try #require(JSONSerialization.jsonObject(with: Data(out.utf8)) as? NSDictionary)
        #expect(kept == ["act": true, "act_model_s": [1.2, 0.8], "mode": "talk", "t_done": 812.5] as NSDictionary)
        #expect(!out.contains("Priya") && !out.contains("abc"))
        #expect(Redact.numbers("not json") == nil)
    }
}
