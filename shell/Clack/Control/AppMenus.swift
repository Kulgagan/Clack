// AppMenus.swift: the front app's menu bar, read and used without opening it on screen.
//
// Calls: AX (AXMenuBar, AXMenu, AXMenuItem children), AXUIElementPerformAction, LabelMatch (ClackCore).
// Needs: Accessibility permission.
// Used by: Capture/ScreenReader.swift (paths), Control/DriveSession.swift (press, for drive.action "menu").

import AppKit
import ApplicationServices
import ClackCore

/// Menus as paths like "File > Export as PDF…". Calls: AX. Needs: Accessibility.
enum AppMenus {
    /// Every enabled menu command, as "File > New Window (cmd+n)", two levels deep plus submenus, within the
    /// time budget. The Apple menu is left out (Shut Down and Log Out live there).
    /// Calls: menuBar, items. Needs: the app's pid.
    static func paths(pid: pid_t, budget: TimeInterval = 0.25, limit: Int = 260) -> [String] {
        let end = ProcessInfo.processInfo.systemUptime + budget
        var out: [String] = []
        /// Walk one menu. Calls: items.
        func walk(_ el: AXUIElement, _ path: String, _ depth: Int) {
            for item in items(el) {
                if ProcessInfo.processInfo.systemUptime > end || out.count >= limit { return }
                let title = AX.string(item, kAXTitleAttribute as String)
                if title.isEmpty || AX.bool(item, kAXEnabledAttribute as String) == false { continue }
                let p = "\(path) > \(title)"
                if depth < 2, !items(item).isEmpty { walk(item, p, depth + 1); continue }
                out.append(p + shortcut(item))
            }
        }
        for top in menuBar(pid) {
            let title = AX.string(top, kAXTitleAttribute as String)
            out.append(title)
            walk(top, title, 1)
        }
        return out
    }

    /// The menu bar's titles, without the Apple menu. Calls: AX. Needs: the app's pid.
    private static func menuBar(_ pid: pid_t) -> [AXUIElement] {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.25)
        guard let bar = AX.element(app, kAXMenuBarAttribute as String) else { return [] }
        return AX.children(bar).filter { !["", "Apple"].contains(AX.string($0, kAXTitleAttribute as String)) }
    }

    /// The items of the menu under an element (its AXMenu child). Calls: AX.children.
    private static func items(_ el: AXUIElement) -> [AXUIElement] {
        AX.children(el).first { AX.string($0, kAXRoleAttribute as String) == (kAXMenuRole as String) }.map(AX.children) ?? []
    }

    /// " (cmd+shift+n)" for an item with a shortcut, else "". Calls: AX.string.
    private static func shortcut(_ item: AXUIElement) -> String {
        let ch = AX.string(item, kAXMenuItemCmdCharAttribute as String)
        guard !ch.isEmpty else { return "" }
        let m = Int(AX.string(item, kAXMenuItemCmdModifiersAttribute as String)) ?? 0  // bits: 1 shift, 2 option, 4 control, 8 no command
        let mods = (m & 4 != 0 ? "ctrl+" : "") + (m & 2 != 0 ? "option+" : "") + (m & 1 != 0 ? "shift+" : "") + (m & 8 == 0 ? "cmd+" : "")
        return " (\(mods)\(ch.lowercased()))"
    }

    /// Choose a command by its path. One level only ("File") opens that menu on screen. Menus an app fills in
    /// when they open are opened first. nil on success, else what went wrong.
    /// Calls: menuBar, items, LabelMatch, AXUIElementPerformAction. Needs: the app in front.
    static func press(_ path: [String], pid: pid_t) async -> String? {
        guard let first = path.first, var el = menuBar(pid).first(where: { LabelMatch.same(AX.string($0, kAXTitleAttribute as String), first) }) else {
            return "there is no \(path.first ?? "") menu"
        }
        for name in path.dropFirst() {
            func find() -> AXUIElement? {
                let all = items(el)
                return all.first { LabelMatch.key(AX.string($0, kAXTitleAttribute as String)) == LabelMatch.key(name) }
                    ?? all.first { LabelMatch.same(AX.string($0, kAXTitleAttribute as String), name) }
            }
            var next = find()
            if next == nil {
                AXUIElementPerformAction(el, kAXPressAction as CFString)
                try? await Task.sleep(nanoseconds: 180_000_000)
                next = find()
            }
            guard let n = next else {
                AXUIElementPerformAction(el, kAXCancelAction as CFString)
                return "there is no \(name) in that menu"
            }
            el = n
        }
        if AX.bool(el, kAXEnabledAttribute as String) == false { return "\(path.last ?? "it") is greyed out" }
        let e = AXUIElementPerformAction(el, kAXPressAction as CFString)
        // A menu command that opens a dialog answers late: that is not a failure.
        return e == .success || e == .cannotComplete ? nil : "the menu did not respond"
    }
}
