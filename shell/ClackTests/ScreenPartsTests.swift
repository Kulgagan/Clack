import Foundation
import Testing
@testable import ClackCore

@Suite struct ScreenPartsTests {
    static let window = [0.0, 30, 1200, 800]

    static func kind(_ role: String, _ subrole: String = "", under parent: String = "AXGroup", at f: [Double]? = nil, modal: Bool = false) -> String? {
        ScreenParts.kind(role: role, subrole: subrole, parent: parent, frame: f, window: window, modal: modal)
    }

    @Test func aSplitWindowHasASidebarAndTheContent() {
        #expect(Self.kind("AXScrollArea", under: "AXSplitGroup", at: [0, 60, 220, 760]) == "sidebar")
        #expect(Self.kind("AXGroup", under: "AXSplitGroup", at: [221, 60, 979, 760]) == "main")
        #expect(Self.kind("AXSplitter", under: "AXSplitGroup", at: [220, 60, 1, 760]) == nil)
        #expect(Self.kind("AXGroup", under: "AXSplitGroup", at: [0, 60, 220, 40]) == nil)  // a strip, not a side
        #expect(Self.kind("AXGroup", at: [0, 60, 220, 760]) == nil)
    }

    @Test func aWebPageSaysWhatItsPartsAre() {
        #expect(Self.kind("AXGroup", "AXLandmarkMain") == "main" && Self.kind("AXGroup", "AXLandmarkContentInfo") == "footer")
        #expect(Self.kind("AXGroup", "AXLandmarkNavigation", at: [0, 100, 200, 600]) == "sidebar")
        #expect(Self.kind("AXGroup", "AXLandmarkNavigation", at: [0, 100, 1200, 50]) == "toolbar")
    }

    @Test func onlyWhatBlocksTheRestIsADialog() {
        #expect(Self.kind("AXSheet") == "dialog" && Self.kind("AXGroup", "AXApplicationDialog", modal: true) == "dialog")
        #expect(Self.kind("AXGroup", "AXApplicationDialog") == "popover")  // a cookie bar at the bottom: the page still works
        #expect(Self.kind("AXMenu") == "menu")
    }

    @Test func identifiersBecomeNamesOnlyWhenTheySaySomething() {
        for (id, name) in [("newNoteButton", "new note"), ("icon-trash", "trash"), ("toolbar_share_btn", "share"), ("sidebar.toggle", "sidebar toggle"),
                           ("_NS:42", ""), ("ember1093", ""), ("css-1x9kd2", ""), ("btn", ""), ("8F2C1A9E-5B7D", ""), ("xqzt", ""), ("", "")] {
            #expect(ScreenParts.name(fromIdentifier: id) == name, "\(id)")
        }
    }

    @Test func listsHaveRows() {
        #expect(ScreenParts.hasRows(role: "AXOutline", subrole: "") && ScreenParts.hasRows(role: "AXList", subrole: "AXContentList") && !ScreenParts.hasRows(role: "AXGroup", subrole: ""))
    }
}
