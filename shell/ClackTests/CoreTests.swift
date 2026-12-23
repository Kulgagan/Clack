import Foundation
import Testing
@testable import ClackCore

// MARK: - ChordStateMachine

@Suite struct ChordTests {
    let ctrl: ModifierSet = [.control]
    let talk: ModifierSet = [.control, .option]
    let dictate: ModifierSet = [.fn, .control]

    @Test func holdTalk() {
        var m = ChordStateMachine()
        #expect(m.flagsChanged(talk, at: 0.0) == [])
        #expect(m.tick(at: 0.08) == [.talkBegin])
        #expect(m.flagsChanged([], at: 2.0) == [.talkEnd(cancelled: false)])
    }

    @Test func talkWithSecondModifierLate() {
        var m = ChordStateMachine()
        _ = m.flagsChanged(ctrl, at: 0.0)
        #expect(m.tick(at: 0.08) == [])  // only Control: keep waiting
        #expect(m.flagsChanged(talk, at: 0.15) == [.talkBegin])
        #expect(m.flagsChanged(ctrl, at: 1.5) == [.talkEnd(cancelled: false)])
        #expect(m.flagsChanged([], at: 1.6) == [])
    }

    @Test func tapIsCancelled() {
        var m = ChordStateMachine()
        _ = m.flagsChanged(talk, at: 0.0)
        #expect(m.tick(at: 0.07) == [.talkBegin])
        #expect(m.flagsChanged([], at: 0.15) == [.talkEnd(cancelled: true)])
    }

    @Test func doubleTapControlOpensTextBox() {
        var m = ChordStateMachine()
        _ = m.flagsChanged(ctrl, at: 0.0)
        _ = m.tick(at: 0.07)
        #expect(m.flagsChanged([], at: 0.10) == [])
        _ = m.flagsChanged(ctrl, at: 0.25)
        #expect(m.flagsChanged([], at: 0.33) == [.typedOpen])
    }

    @Test func slowControlTapsDoNothing() {
        var m = ChordStateMachine()
        _ = m.flagsChanged(ctrl, at: 0.0)
        _ = m.flagsChanged([], at: 0.1)
        _ = m.flagsChanged(ctrl, at: 1.0)
        #expect(m.flagsChanged([], at: 1.1) == [])
    }

    @Test func dictateDoubleTapHandsFree() {
        var m = ChordStateMachine()
        _ = m.flagsChanged(dictate, at: 0.0)
        #expect(m.tick(at: 0.07) == [.dictateBegin])
        #expect(m.flagsChanged([], at: 0.12) == [.dictateEnd(cancelled: true)])
        _ = m.flagsChanged(dictate, at: 0.2)
        #expect(m.tick(at: 0.27) == [.dictateBegin])
        #expect(m.flagsChanged([], at: 0.33) == [.dictateEnd(cancelled: true), .handsFreeStart])
        #expect(m.handsFree)
        // a single press stops hands-free
        _ = m.flagsChanged(dictate, at: 5.0)
        #expect(m.tick(at: 5.08) == [.handsFreeStop])
        #expect(!m.handsFree)
    }

    @Test func keyPressCancels() {
        var m = ChordStateMachine()
        _ = m.flagsChanged(talk, at: 0.0)
        _ = m.tick(at: 0.08)
        #expect(m.keyDown(8, at: 0.5) == [.talkEnd(cancelled: true)])  // ctrl+option+c
        #expect(m.flagsChanged([], at: 0.6) == [])
    }

    @Test func shortcutDuringSettleIgnored() {
        var m = ChordStateMachine()
        _ = m.flagsChanged(ctrl, at: 0.0)
        #expect(m.keyDown(8, at: 0.03) == [])  // ctrl+c
        #expect(m.tick(at: 0.1) == [])
        #expect(m.flagsChanged([], at: 0.2) == [])
    }

    @Test func otherModifiersIgnored() {
        var m = ChordStateMachine()
        _ = m.flagsChanged([.command, .control], at: 0.0)
        #expect(m.tick(at: 0.1) == [])
        #expect(m.flagsChanged([], at: 0.5) == [])
    }

    @Test func escapeObserved() {
        var m = ChordStateMachine()
        #expect(m.keyDown(53, at: 1.0) == [.escape])
    }

    @Test func rebinding() {
        var m = ChordStateMachine(config: ChordConfig(talk: "ctrl+shift", dictate: "ctrl+option", typed: "ctrl ctrl"))
        _ = m.flagsChanged([.control, .shift], at: 0)
        #expect(m.tick(at: 0.08) == [.talkBegin])
    }
}

// MARK: - DisplayMap

@Suite struct DisplayMapTests {
    let map = DisplayMap(displays: [
        DisplayGeometry(id: 1, x: 0, y: 0, width: 1512, height: 982, scale: 2),
        DisplayGeometry(id: 2, x: 1512, y: -200, width: 1920, height: 1080, scale: 1),
    ])

    @Test func displayToGlobal() {
        let g = map.toGlobal(displayId: 2, x: 100, y: 50)!
        #expect(g.x == 1612 && g.y == -150)
    }

    @Test func clamping() {
        let g = map.toGlobal(displayId: 1, x: 5000, y: -10)!
        #expect(g.x == 1512 && g.y == 0)
    }

    @Test func displayUnderPoint() {
        #expect(map.display(atGlobalX: 1600, y: 0)?.id == 2)
        #expect(map.display(atGlobalX: 10, y: 10)?.id == 1)
    }
}

// MARK: - Strokes

@Suite struct StrokeTests {
    @Test func point() { #expect(StrokeClassifier.classify([[10, 10], [15, 12], [20, 15]]).kind == .point) }

    @Test func circle() {
        let pts = (0...20).map { i -> [Double] in
            let a = Double(i) / 20 * 2 * .pi
            return [200 + 60 * cos(a), 200 + 40 * sin(a)]
        }
        let s = StrokeClassifier.classify(pts)
        #expect(s.kind == .circle)
        #expect(zip(s.bbox, [140.0, 160, 260, 240]).allSatisfy { abs($0 - $1) <= 1 })
    }

    @Test func scribble() {
        let s = StrokeClassifier.classify([[0, 0], [100, 0], [0, 10], [100, 10]])
        #expect(s.kind == .scribble && s.bbox == [-12, -12, 112, 22])
    }

    @Test func ignore() { #expect(StrokeClassifier.classify([[0, 0], [30, 0], [45, 0]]).kind == .ignore) }
}

// MARK: - HexColor (settings buddy.color)

@Suite struct HexColorTests {
    @Test func parsesLongAndShortForms() {
        let c = HexColor("#FF5A36")!
        #expect(c.red == 1 && c.green == 90.0 / 255 && c.blue == 54.0 / 255)
        #expect(HexColor("ff5a36") == c)
        #expect(HexColor(" #abc ")?.hex == "#AABBCC")
        #expect(HexColor.clack.hex == "#FF5A36")
    }

    @Test func rejectsAnythingElse() {
        for s in ["", "#", "#12345", "#1234567", "red", "#GG0000", "+12345", "#ff5a36;alert(1)", "#ＦＦ5A36"] {
            #expect(HexColor(s) == nil, "\(s)")
        }
    }
}

// MARK: - models.progress

@Suite struct ModelsProgressTests {
    @Test func decodesTheFixtureWithDownloadFraction() throws {
        let data = try Data(contentsOf: FixtureTests.fixturesDir.appendingPathComponent("models.progress.json"))
        guard case .modelsProgress(let p) = try BrainMessage.decode(data) else { Issue.record("not models.progress"); return }
        #expect(!p.ready && p.error == nil && p.summary.hasPrefix("Downloading speech recognition"))
        #expect(p.steps.map(\.id).first == "stt" && p.steps.last?.id == "warmup")
        let f = try #require(p.steps[0].fraction)
        #expect(abs(f - 520.0 / 1240.0) < 1e-9)
        #expect(p.steps[1].fraction == nil)  // waiting: no bar
    }

    @Test func fractionNeedsAKnownSizeAndStaysInRange() {
        #expect(ModelStep(id: "a", label: "A", state: "downloading", doneBytes: 10).fraction == nil)
        #expect(ModelStep(id: "a", label: "A", state: "downloading", doneBytes: 20, totalBytes: 10).fraction == 1)
        #expect(ModelStep(id: "a", label: "A", state: "loading", doneBytes: 5, totalBytes: 10).fraction == nil)
    }
}

// MARK: - Protocol fixtures

@Suite struct FixtureTests {
    static var fixturesDir: URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("protocol/fixtures")
    }

    @Test func allFixturesDecode() throws {
        let files = try FileManager.default.contentsOfDirectory(at: Self.fixturesDir, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "json" }
        #expect(files.count >= 40)
        for f in files {
            let data = try Data(contentsOf: f)
            struct T: Decodable { var type: String }
            let type = try JSONDecoder().decode(T.self, from: data).type
            if let shellType = shellMessageTypes[type] {
                _ = try JSONDecoder().decode(shellType, from: data)
            } else {
                #expect(BrainMessage.knownTypes.contains(type), "unknown type \(type)")
                let msg = try BrainMessage.decode(data)
                if case .unknown = msg { Issue.record("\(type) decoded as unknown") }
            }
        }
    }

    @Test func shellEncodingRoundTrip() throws {
        let m = TurnBegin(turnId: "t1", mode: "talk", frontmostApp: FrontApp(bundleId: "a", name: "A", pid: 1),
                          windowTitle: "W", display: TurnDisplay(id: 1, sizePt: [1512, 982], scale: 2),
                          focusedElement: FocusedElementInfo())
        let data = try encodeShellMessage(m)
        let obj = try JSONSerialization.jsonObject(with: data) as! [String: Any]
        #expect(obj["type"] as? String == "turn.begin")
        #expect(obj["turn_id"] as? String == "t1")
        let back = try JSONDecoder().decode(TurnBegin.self, from: data)
        #expect(back.display.sizePt == [1512, 982])
    }
}

@Suite struct AppMatchTests {
    @Test func keysDropFillerWords() {
        #expect(AppMatch.key("my System Settings app") == "systemsettings")
        #expect(AppMatch.key("Calendar.app") == "calendar")
        #expect(AppMatch.key("App Store") == "appstore")
        #expect(AppMatch.key("the Calendar") == "calendar")
    }

    @Test func bestMatchesExactThenPrefixThenContainsThenInside() {
        let names = ["Visual Studio Code", "Spotify", "Notes", "Notion", "Google Chrome"]
        #expect(AppMatch.best("notes", among: names) == 2)
        #expect(AppMatch.best("Noti", among: names) == 3)
        #expect(AppMatch.best("studio", among: names) == 0)
        #expect(AppMatch.best("spotify music", among: names) == 1)
        #expect(AppMatch.best("no", among: names) == nil)  // too short to guess
        #expect(AppMatch.best("noti", among: names, exactOnly: true) == nil)
        #expect(AppMatch.best("Photoshop", among: names) == nil)
    }

    @Test func onlyWebsitesBecomeURLs() {
        #expect(AppMatch.webURL("github.com")?.absoluteString == "https://github.com")
        #expect(AppMatch.webURL("https://example.com/a?b=1")?.host == "example.com")
        #expect(AppMatch.webURL("Calendar") == nil)
        #expect(AppMatch.webURL("System Settings") == nil)
        #expect(AppMatch.webURL("file:///etc/hosts") == nil)
        #expect(AppMatch.webURL("javascript:alert(1)") == nil)
        #expect(AppMatch.webURL("ftp://example.com") == nil)
    }
}

@Suite struct SettingsPaneTests {
    @Test func aPaneIsKnownByItsWindowTitle() throws {
        for (said, title) in [("Wi-Fi settings", "wifi"), ("do not disturb settings", "focus"), ("dark mode settings", "appearance"), ("Desktop & Dock settings", "desktopdock"),
                              ("Sound settings", "sound"), ("privacy settings", "privacysecurity")] {
            #expect(AppMatch.paneName(try #require(AppMatch.settingsURL(said))) == title, "\(said)")
        }
        #expect(AppMatch.paneName(URL(string: "x-apple.systempreferences:com.example.unknown")!) == nil)
    }

    @Test func settingsOpenOnTheirPane() {
        #expect(AppMatch.settingsURL("Bluetooth settings")?.absoluteString == "x-apple.systempreferences:com.apple.BluetoothSettings")
        #expect(AppMatch.settingsURL("System Settings > Sound")?.absoluteString.hasSuffix("Sound-Settings.extension") == true)
        #expect(AppMatch.settingsURL("Wi-Fi settings")?.absoluteString.hasSuffix("wifi-settings-extension") == true)
        #expect(AppMatch.settingsURL("System Settings") == nil)  // just the app
        #expect(AppMatch.settingsURL("Battery") == nil)          // could be an app of that name
    }
}

@Suite struct LabelMatchTests {
    @Test func theSameControlUnderASlightlyDifferentName() {
        #expect(LabelMatch.same("Export as PDF…", "export as pdf"))
        #expect(LabelMatch.same("Inbox (12)", "Inbox (13)"))
        #expect(LabelMatch.same("Quarterly planning", "Quarterly p1anning"))  // one letter misread
        #expect(LabelMatch.same("A very long label that was cut at sixty", "A very long label that was cut at sixty characters here"))
    }

    @Test func differentControlsNeverMatch() {
        for (a, b) in [("Delete", "Duplicate"), ("Send", "Save"), ("On", "Off"), ("Reply", "Reply All"), ("Light", "Dark"), ("Delete", "")] {
            #expect(!LabelMatch.same(a, b), "\(a) / \(b)")
        }
    }
}

@Suite struct FrameGridTests {
    /// A grey frame with some rectangles painted white.
    static func frame(_ rects: [(Int, Int, Int, Int)], w: Int = 160, h: Int = 100) -> FrameGrid {
        var px = [UInt8](repeating: 40, count: w * h)
        for (x, y, rw, rh) in rects { for j in y..<(y + rh) { for i in x..<(x + rw) { px[j * w + i] = 250 } } }
        return FrameGrid(width: w, height: h, pixels: px)
    }

    @Test func nothingChangedMeansNothingToRead() {
        let a = Self.frame([(10, 10, 20, 8)])
        #expect(a.changedFraction(from: a) == 0 && a.changedBoxes(from: a).isEmpty)
    }

    @Test func aMenuOpeningIsOneSmallArea() throws {
        let boxes = Self.frame([(40, 0, 30, 50)]).changedBoxes(from: Self.frame([]))
        let b = try #require(boxes.first)
        #expect(boxes.count == 1 && b.x1 <= 0.25 && b.x2 >= 0.4375 && b.area < 0.15)
    }

    @Test func farApartChangesStayApartUpToTheLimit() {
        let many = Self.frame((0..<8).map { ($0 * 20, ($0 % 2) * 80, 6, 6) })
        #expect(many.changedBoxes(from: Self.frame([]), limit: 4).count == 4)
        #expect(Self.frame([(0, 0, 8, 8), (150, 90, 8, 8)]).changedBoxes(from: Self.frame([])).count == 2)
    }

    @Test func aSwitchThatFlipsIsSeenAndKnownByItsPlace() {
        let off = Self.frame([]), on = Self.frame([(64, 40, 7, 4)])  // a switch at 1/8 size: until 2026-12-22 this counted as "still"
        let moved = on.changed(from: off)
        #expect(!moved.isEmpty && moved.count <= 6 && off.changed(from: off).isEmpty)
        #expect(moved.isSubset(of: on.tiles(under: .init(x1: 0.4, y1: 0.4, x2: 0.44, y2: 0.44))))
        #expect(moved.isDisjoint(with: on.tiles(under: .init(x1: 0.8, y1: 0.8, x2: 0.9, y2: 0.9))))
        #expect(on.tiles(under: .init(x1: -1, y1: -1, x2: 2, y2: 2)).count == 40 * 25)  // off the edge is cut, not a crash
    }

    @Test func anotherSizeIsAllNew() {
        #expect(Self.frame([], w: 80).changedBoxes(from: Self.frame([])) == [FrameGrid.Box(x1: 0, y1: 0, x2: 1, y2: 1)])
    }

    @Test func linesInAChangedAreaAreReplacedAndTheRestKept() {
        let old = [ScreenTextItem(text: "Title", frame: [10, 10, 80, 16]), ScreenTextItem(text: "Wi-Fi off", frame: [100, 200, 90, 16])]
        let area = ScreenLines.grow([150, 204, 10, 6], over: old, pad: 2, width: 800, height: 600)
        #expect(area[0] <= 100 && area[0] + area[2] >= 190)  // the whole line, not half of it
        let now = ScreenLines.replace(old, in: [area], with: [ScreenTextItem(text: "Wi-Fi on", frame: [100, 200, 86, 16])])
        #expect(now.map(\.text) == ["Title", "Wi-Fi on"])
    }
}

@Suite struct DataItemTests {
    @Test func wireTimesRoundTripInLocalTime() throws {
        let tz = TimeZone(identifier: "America/Toronto")!
        let d = try #require(DataItem.parseWireTime("2026-12-16T09:30", timeZone: tz))
        #expect(DataItem.wireTime(d, timeZone: tz) == "2026-12-16T09:30")
        let midnight = try #require(DataItem.parseWireTime("2026-12-16", timeZone: tz))
        #expect(DataItem.wireTime(midnight, timeZone: tz) == "2026-12-16T00:00")
        #expect(DataItem.parseWireTime("tomorrow") == nil)
    }

    @Test func actionResultFixtureKeepsItsItems() throws {
        let data = try Data(contentsOf: FixtureTests.fixturesDir.appendingPathComponent("action.result.json"))
        let r = try JSONDecoder().decode(ActionResult.self, from: data)
        #expect(r.items.count == 2 && r.items[1].allDay && r.items[1].location == "")
        #expect(r.screenText.first?.text == "Standup")
    }
}

@Suite struct CaptionPagerTests {
    /// 10 pt per character, 5 pt per space, 200 pt lines: about 20 characters a line.
    static func pages(_ text: String, lines: Int = 2) -> [String] {
        let words = text.split(separator: " ").map(String.init)
        return CaptionPager.pages(words: words, maxWidth: 200, maxLines: lines, space: 5, measure: { Double($0.count) * 10 })
            .map { words[$0].joined(separator: " ") }
    }

    @Test func shortSentenceIsOnePage() {
        #expect(Self.pages("The sun heats the water.") == ["The sun heats the water."])
    }

    @Test func longSentenceIsSplitNotCutOff() {
        let text = "The water cycle is a continuous process, where water moves around our planet and never stops moving at all."
        let p = Self.pages(text)
        #expect(p.count >= 2)
        #expect(p.joined(separator: " ") == text)  // every word is shown, nothing truncated
    }

    @Test func pagesTurnAfterPunctuationWhenTheyCan() {
        let p = Self.pages("High up in the cold sky, the vapor cools into tiny drops that gather and form big grey clouds.")
        #expect(p[0].hasSuffix("sky,"))
    }

    @Test func aStubLastPageJoinsThePageBefore() {
        let p = Self.pages("Rain falls on the hills and runs to the rivers again now", lines: 3)
        #expect(p.count == 1)
    }

    @Test func estimatedMarksSpanTheDurationInOrder() {
        let m = CaptionPager.estimatedMarks(words: ["The", "sun,", "heats", "water."], durationMs: 2000)
        #expect(m.first == 0 && m == m.sorted() && m.last! < 2000)
    }

    @Test func positionFollowsTheVoice() {
        let pages: [Range<Int>] = [0..<4, 4..<8]
        let marks = [0, 300, 600, 900, 1200, 1500, 1800, 2100]
        #expect(CaptionPager.position(at: 0, marks: marks, pages: pages) == (0, 1))
        #expect(CaptionPager.position(at: 950, marks: marks, pages: pages) == (0, 4))
        #expect(CaptionPager.position(at: 1250, marks: marks, pages: pages) == (1, 5))
        #expect(CaptionPager.position(at: 9999, marks: marks, pages: pages) == (1, 8))
    }
}

// MARK: - ChromiumBrowsers

@Suite struct ChromiumBrowsersTests {
    @Test func chromiumBrowsersMatch() {
        for id in ["com.google.Chrome", "com.google.Chrome.canary", "com.brave.Browser", "com.microsoft.edgemac",
                   "company.thebrowser.Browser", "com.vivaldi.Vivaldi", "org.chromium.Chromium"] {
            #expect(ChromiumBrowsers.contains(bundleId: id), "\(id)")
        }
    }

    @Test func otherAppsDoNotMatch() {
        for id in ["com.apple.Safari", "org.mozilla.firefox", "com.tinyspeck.slackmacgap", "com.microsoft.VSCode",
                   "com.apple.Notes", ""] {
            #expect(!ChromiumBrowsers.contains(bundleId: id), "\(id)")
        }
    }
}

// MARK: - ReleaseWiggle

@Suite struct ReleaseWiggleTests {
    @Test func startsAndEndsAtRest() {
        let k = ReleaseWiggle.keyframes()
        #expect(k.values.first == 0)
        #expect(k.values.last == 0)
        #expect(k.times.first == 0 && k.times.last == 1)
        #expect(zip(k.times, k.times.dropFirst()).allSatisfy { $0 < $1 })
    }

    @Test func aFewSwingsThatDieAway() {
        let k = ReleaseWiggle.keyframes(count: 200)
        let degrees = k.values.map { $0 * 180 / Double.pi }
        let peak = degrees.map(abs).max() ?? 0
        #expect(peak > 8 && peak <= 16)  // playful, never a spin
        let crossings = zip(degrees, degrees.dropFirst()).filter { $0 * $1 < 0 }.count
        #expect(crossings >= 3 && crossings <= 7)  // two or three swings each way, not a buzz
        let lastThird = degrees.suffix(degrees.count / 3).map(abs).max() ?? 0
        #expect(lastThird < peak * 0.25)  // settles instead of wobbling on
    }
}
