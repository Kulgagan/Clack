// ScreenParts.swift (ClackCore): which part of a window something is in, and a name for controls that have none.
//
// Accessibility gives a tree; the brain needs to know what is in front, what is the content and what is beside it, and
// which things are one row. AX/AXSnapshot.swift asks here while it walks.
//
// Calls: nothing (pure, unit tested).
// Needs: roles, subroles and frames as Accessibility gives them.
// Used by: AX/AXSnapshot.swift, ClackTests/ScreenPartsTests.swift.

import Foundation

/// The parts of a window and the rows in it. Calls: nothing.
public enum ScreenParts {
    /// The part an element starts ("dialog", "menu", "popover", "main", "sidebar", "toolbar", "footer"), nil if it is only
    /// inside one. parent: the role it is directly under. modal: it says the rest cannot be used meanwhile.
    /// Calls: nothing. Needs: frames as [x, y, w, h] in the same coordinates.
    public static func kind(role: String, subrole: String, parent: String, frame: [Double]?, window: [Double]?, modal: Bool) -> String? {
        switch role {
        case "AXSheet": return "dialog"
        case "AXMenu": return "menu"
        case "AXPopover": return "popover"
        case "AXToolbar": return "toolbar"
        default: break
        }
        switch subrole {
        case "AXApplicationDialog", "AXApplicationAlertDialog": return modal ? "dialog" : "popover"
        case "AXLandmarkMain": return "main"
        case "AXLandmarkBanner", "AXLandmarkSearch": return "toolbar"
        case "AXLandmarkContentInfo": return "footer"
        case "AXLandmarkNavigation", "AXLandmarkComplementary":  // down the side, or a line of links across the top
            guard let f = frame else { return "sidebar" }
            return f[3] > f[2] ? "sidebar" : "toolbar"
        default: break
        }
        // A split window (Finder, Mail, Notes, System Settings): the narrow, tall part at the left edge is the sidebar.
        if parent == "AXSplitGroup", role != "AXSplitter", let f = frame, let w = window, w[2] > 0, w[3] > 0, f[3] > 0.5 * w[3] {
            return f[0] - w[0] < 24 && f[2] < 0.38 * w[2] ? "sidebar" : "main"
        }
        return nil
    }

    /// Is a child of this element a row, a card or a list entry of its own? Calls: nothing.
    public static func hasRows(role: String, subrole: String) -> Bool {
        ["AXTable", "AXOutline", "AXList", "AXGrid", "AXCollection"].contains(role) || ["AXContentList", "AXCollectionList", "AXDescriptionList"].contains(subrole)
    }

    /// Words that say what kind of thing it is, not which one. Calls: nothing.
    private static let empty: Set<String> = ["button", "btn", "icon", "item", "view", "cell", "control", "toolbar", "image", "img", "svg", "ns", "ui", "id", "ax", "container", "wrapper",
                                             "label", "field", "text", "main", "content", "default", "primary", "secondary", "small", "large", "active", "react", "aria", "root"]

    /// A name out of a developer's identifier or class: "newNoteButton" -> "new note", "icon-trash" -> "trash". "" when it
    /// says nothing ("_NS:42", "ember1093", a UUID). Calls: nothing.
    public static func name(fromIdentifier id: String) -> String {
        guard !id.hasPrefix("_NS:"), id.count <= 60 else { return "" }
        var words: [String] = [], word = "", before: Character = " "
        for c in id {
            if !c.isLetter || (c.isUppercase && before.isLowercase) {
                words.append(word)
                word = ""
            }
            if c.isLetter { word.append(c) }
            before = c
        }
        words.append(word)
        // digits in the middle of letters: made up by a machine ("a1b2c3", "css-1x9kd2")
        let digits = id.filter(\.isNumber).count
        if digits > 2 { return "" }
        let said = words.map { $0.lowercased() }.filter { $0.count > 1 && !empty.contains($0) }
        let vowels: (String) -> Bool = { $0.contains { "aeiouy".contains($0) } }
        guard !said.isEmpty, said.count <= 5, said.allSatisfy(vowels), said.joined().count >= 3 else { return "" }
        return said.joined(separator: " ")
    }
}
