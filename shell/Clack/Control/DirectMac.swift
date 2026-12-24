// DirectMac.swift: the Mac itself: volume, dark mode, Wi-Fi, what is playing, screenshots, windows and tabs.
//
// What has a public way is done that way: CoreAudio for the volume, CoreWLAN for Wi-Fi, Accessibility for windows, System Events for
// dark mode, the keyboard's media keys for whatever is playing. Bluetooth, brightness and Do Not Disturb have none: they are not
// here, and the brain does them on the screen.
//
// Calls: CoreAudio, CoreWLAN, CGEvent (media keys), ScreenCapture, AX, AppMenus, InputSynth, DirectActions.script.
// Needs: Accessibility (windows, tabs, media keys), Screen Recording (screenshots), Automation for System Events (dark mode).
// Used by: Control/DirectActions.swift.

import AppKit
@preconcurrency import ApplicationServices
import AudioToolbox
import ClackCore
import CoreAudio
import CoreWLAN
import ImageIO
import UniformTypeIdentifiers

/// Direct actions on the Mac itself. Calls: see the file header.
enum DirectMac {
    // MARK: - volume

    /// The output device sound goes to now. Calls: AudioObjectGetPropertyData.
    private static func output() -> AudioDeviceID? {
        var id = AudioDeviceID(0), size = UInt32(MemoryLayout<AudioDeviceID>.size)
        var at = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDefaultOutputDevice, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        return AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &at, 0, nil, &size, &id) == noErr && id != 0 ? id : nil
    }

    private static func address(_ s: AudioObjectPropertySelector) -> AudioObjectPropertyAddress {
        AudioObjectPropertyAddress(mSelector: s, mScope: kAudioDevicePropertyScopeOutput, mElement: kAudioObjectPropertyElementMain)
    }

    private static func get<T>(_ dev: AudioObjectID, _ s: AudioObjectPropertySelector, _ start: T) -> T? {
        var at = address(s), v = start, size = UInt32(MemoryLayout<T>.size)
        guard AudioObjectHasProperty(dev, &at) else { return nil }
        return withUnsafeMutablePointer(to: &v) { AudioObjectGetPropertyData(dev, &at, 0, nil, &size, $0) } == noErr ? v : nil
    }

    private static func set<T>(_ dev: AudioObjectID, _ s: AudioObjectPropertySelector, _ value: T) -> Bool {
        var at = address(s), v = value, can = DarwinBoolean(false)
        guard AudioObjectHasProperty(dev, &at), AudioObjectIsPropertySettable(dev, &at, &can) == noErr, can.boolValue else { return false }
        return withUnsafeMutablePointer(to: &v) { AudioObjectSetPropertyData(dev, &at, 0, nil, UInt32(MemoryLayout<T>.size), $0) } == noErr
    }

    /// to: 0 to 100; by: "+", "-", "+20", "half"; mute. An output without a volume of its own (many HDMI screens) says so.
    /// Calls: get, set.
    static func volume(_ a: [String: JSONValue]) throws -> DirectOutcome {
        guard let dev = output() else { throw DirectError(code: "failed", data: ["say": .string("There is no sound output right now.")]) }
        let main = kAudioHardwareServiceDeviceProperty_VirtualMainVolume
        let was = get(dev, main, Float32(0)), muted = get(dev, kAudioDevicePropertyMute, UInt32(0))
        let fixed = DirectError(code: "failed", data: ["say": .string("This sound output has no volume your Mac can change. Use its own buttons.")])
        var undo: [String: JSONValue] = [:]
        if let m = a["mute"]?.boolValue {
            if set(dev, kAudioDevicePropertyMute, UInt32(m ? 1 : 0)) {
                undo = ["mute": .bool((muted ?? 0) != 0)]
            } else if let was, set(dev, main, m ? 0 : max(was, 0.3)) {  // no mute of its own: volume 0, and back to what it was
                undo = ["to": .number(Double((was * 100).rounded()))]
            } else { throw fixed }
        } else {
            guard let was else { throw fixed }
            var to = was
            if let n = a.number("to") { to = Float32(n / 100) }
            let by = a.text("by")
            if by == "half" { to = was / 2 } else if let sign = by.first { to = was + (sign == "-" ? -1 : 1) * (Float32(by.dropFirst()) ?? 12) / 100 }
            guard set(dev, main, min(1, max(0, to))) else { throw fixed }
            if to > 0, (muted ?? 0) != 0 { _ = set(dev, kAudioDevicePropertyMute, UInt32(0)) }  // "volume to 40" on a muted Mac means to hear it
            undo = ["to": .number(Double((was * 100).rounded()))]
        }
        let level = Int(((get(dev, main, Float32(0)) ?? 0) * 100).rounded()), silent = (get(dev, kAudioDevicePropertyMute, UInt32(0)) ?? 0) != 0
        return (["level": .number(Double(level)), "muted": .bool(silent || (a["mute"]?.boolValue == true && level == 0))], DirectUndo("volume", undo))
    }

    // MARK: - looks and network

    private static var isDark: Bool { CFPreferencesCopyValue("AppleInterfaceStyle" as CFString, kCFPreferencesAnyApplication, kCFPreferencesCurrentUser, kCFPreferencesAnyHost) as? String == "Dark" }

    /// Dark or light, through System Events (the public way; macOS asks once). Calls: DirectActions.script.
    static func dark(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        let want = a["on"]?.boolValue ?? true, was = isDark
        if want != was {
            _ = try await DirectActions.script("tell application \"System Events\" to tell appearance preferences to set dark mode to \(want)", app: "System Events")
            for _ in 0..<30 {
                CFPreferencesAppSynchronize(kCFPreferencesAnyApplication)
                if isDark == want { break }
                try await Task.sleep(nanoseconds: 50_000_000)
            }
        }
        return (["on": .bool(isDark)], DirectUndo("dark", ["on": .bool(was)]))
    }

    /// Wi-Fi on or off. Calls: CoreWLAN.
    static func wifi(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        guard let i = CWWiFiClient.shared().interface() else { throw DirectError(code: "failed", data: ["say": .string("This Mac has no Wi-Fi.")]) }
        let want = a["on"]?.boolValue ?? true, was = i.powerOn()
        do { if want != was { try i.setPower(want) } } catch { throw DirectError.notSupported }  // a Mac that asks for a password for this: on the screen
        for _ in 0..<40 where i.powerOn() != want { try await Task.sleep(nanoseconds: 50_000_000) }
        return (["on": .bool(i.powerOn())], DirectUndo("wifi", ["on": .bool(was)]))
    }

    // MARK: - what is playing

    /// Is any app but Clack sending sound out now? Calls: CoreAudio's process list (macOS 14.2).
    private static func playing() -> Bool {
        var at = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyProcessObjectList, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        var size = UInt32(0)
        guard AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &at, 0, nil, &size) == noErr, size > 0 else { return false }
        var list = [AudioObjectID](repeating: 0, count: Int(size) / MemoryLayout<AudioObjectID>.size)
        guard AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &at, 0, nil, &size, &list) == noErr else { return false }
        let me = ProcessInfo.processInfo.processIdentifier
        return list.contains { p in
            func ask<T>(_ s: AudioObjectPropertySelector, _ start: T) -> T? {
                var at = AudioObjectPropertyAddress(mSelector: s, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
                var v = start, size = UInt32(MemoryLayout<T>.size)
                return withUnsafeMutablePointer(to: &v) { AudioObjectGetPropertyData(p, &at, 0, nil, &size, $0) } == noErr ? v : nil
            }
            guard ask(kAudioProcessPropertyIsRunningOutput, UInt32(0)) == 1, let pid = ask(kAudioProcessPropertyPID, pid_t(0)), pid != me else { return false }
            // The brain's own voice is not "what is playing".
            return NSRunningApplication(processIdentifier: pid) != nil || !isMine(pid)
        }
    }

    /// Is this process one Clack started (the brain, its speaker)? Calls: sysctl.
    private static func isMine(_ pid: pid_t) -> Bool {
        var p = pid
        for _ in 0..<6 {
            var info = kinfo_proc(), size = MemoryLayout<kinfo_proc>.stride, mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, p]
            guard sysctl(&mib, 4, &info, &size, nil, 0) == 0, size > 0 else { return false }
            p = info.kp_eproc.e_ppid
            if p == ProcessInfo.processInfo.processIdentifier { return true }
            if p <= 1 { return false }
        }
        return false
    }

    /// Play, pause, next, previous, with the media keys: they reach whatever app is playing. Play and pause are one key, so it is only
    /// pressed when it does what was asked. Calls: playing, CGEvent.
    static func media(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        let what = a.text("do"), was = playing()
        if what == "pause", !was { throw DirectError(code: "nothing_playing") }
        if what == "play", was { return (["playing": .bool(true)], nil) }
        let key: Int32 = ["next": NX_KEYTYPE_NEXT, "previous": NX_KEYTYPE_PREVIOUS][what] ?? NX_KEYTYPE_PLAY
        await MainActor.run {
            for down in [true, false] {
                let data = Int((key << 16) | ((down ? 0xA : 0xB) << 8))
                NSEvent.otherEvent(with: .systemDefined, location: .zero, modifierFlags: NSEvent.ModifierFlags(rawValue: down ? 0xA00 : 0xB00), timestamp: 0, windowNumber: 0, context: nil,
                                   subtype: 8, data1: data, data2: -1)?.cgEvent?.post(tap: .cghidEventTap)
            }
        }
        guard what == "play" || what == "pause" else { return (["done": .bool(true)], DirectUndo("media", ["do": .string(what == "next" ? "previous" : "next")])) }
        for _ in 0..<50 where playing() != (what == "play") { try await Task.sleep(nanoseconds: 50_000_000) }
        let now = playing()
        if what == "play", !now { throw DirectError(code: "nothing_playing") }
        return (["playing": .bool(now)], DirectUndo("media", ["do": .string(what == "play" ? "pause" : "play")]))
    }

    // MARK: - screenshots

    /// A PNG where macOS puts its own (com.apple.screencapture's folder, else the Desktop), named the same way, then shown in the
    /// Finder. Calls: ScreenCapture, ImageIO.
    static func screenshot(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        guard Permissions.screen else { throw DirectError.denied("Screen") }
        let front = await MainActor.run { NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0 }
        guard let display = AppWindow.display(pid: front) ?? Displays.forTurn() else { throw DirectError(code: "failed") }
        var image = try await ScreenCapture.capture(displayId: display.id).cgImage
        if a.text("what") == "window" {
            guard let f = AppWindow.focused(pid: front, display: display).frame else { throw DirectError(code: "failed", data: ["say": .string("There is no window in front to take a picture of.")]) }
            let k = Double(image.width) / display.width
            guard let cut = image.cropping(to: CGRect(x: f[0] * k, y: f[1] * k, width: f[2] * k, height: f[3] * k).integral) else { throw DirectError(code: "failed") }
            image = cut
        }
        let set = CFPreferencesCopyAppValue("location" as CFString, "com.apple.screencapture" as CFString) as? String
        let folder = set.map { URL(fileURLWithPath: ($0 as NSString).expandingTildeInPath) } ?? FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Desktop")
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd 'at' HH.mm.ss"
        let url = folder.appendingPathComponent("Screenshot \(f.string(from: Date())).png")
        guard let out = CGImageDestinationCreateWithURL(url as CFURL, UTType.png.identifier as CFString, 1, nil) else { throw DirectError.denied("Files") }
        CGImageDestinationAddImage(out, image, nil)
        guard CGImageDestinationFinalize(out) else { throw DirectError.denied("Files") }
        await MainActor.run { NSWorkspace.shared.activateFileViewerSelecting([url]) }
        let there = (try? url.checkResourceIsReachable()) ?? false
        return (["exists": .bool(there), "name": .string(url.lastPathComponent), "folder": .string(FileManager.default.displayName(atPath: folder.path))], DirectUndo("file.back", ["from": .string(url.path), "trash": .bool(true)]))
    }

    // MARK: - windows

    /// The front app's window with the keyboard, and its frame in global points. Calls: AXSnapshot.window.
    private static func window() async throws -> (AXUIElement, pid_t) {
        guard Permissions.ax else { throw DirectError.denied("Accessibility") }
        let pid = await MainActor.run { NSWorkspace.shared.frontmostApplication?.processIdentifier ?? 0 }
        let app = AXUIElementCreateApplication(pid)
        guard let w = AXSnapshot.window(of: app).window else { throw DirectError(code: "failed", data: ["say": .string("There is no window in front.")]) }
        AXUIElementSetMessagingTimeout(w, 1)
        return (w, pid)
    }

    private static func place(_ w: AXUIElement, _ r: CGRect) {
        var (p, s) = (r.origin, r.size)
        // Size, place, size again: a window at the edge refuses a size that would not fit where it still is.
        for _ in 0..<2 {
            if let v = AXValueCreate(.cgSize, &s) { AXUIElementSetAttributeValue(w, kAXSizeAttribute as CFString, v) }
            if let v = AXValueCreate(.cgPoint, &p) { AXUIElementSetAttributeValue(w, kAXPositionAttribute as CFString, v) }
        }
    }

    /// The part of the screen a window should fill, in global points. Calls: nothing. Needs: the space without menu bar and Dock.
    static func target(_ what: String, in v: CGRect, now f: CGRect) -> CGRect? {
        switch what {
        case "left": return CGRect(x: v.minX, y: v.minY, width: v.width / 2, height: v.height)
        case "right": return CGRect(x: v.midX, y: v.minY, width: v.width / 2, height: v.height)
        case "top": return CGRect(x: v.minX, y: v.minY, width: v.width, height: v.height / 2)
        case "bottom": return CGRect(x: v.minX, y: v.midY, width: v.width, height: v.height / 2)
        case "fill": return v
        case "centre": return CGRect(x: v.midX - min(f.width, v.width) / 2, y: v.midY - min(f.height, v.height) / 2, width: min(f.width, v.width), height: min(f.height, v.height))
        default: return nil
        }
    }

    /// The usable part of the screen a frame is on, or of the next screen. Calls: NSScreen.
    @MainActor private static func space(for f: CGRect, next: Bool) -> CGRect? {
        let main = Displays.primaryHeight, screens = NSScreen.screens
        func global(_ r: NSRect) -> CGRect { CGRect(x: r.minX, y: main - r.maxY, width: r.width, height: r.height) }
        guard let i = screens.firstIndex(where: { global($0.frame).contains(CGPoint(x: f.midX, y: f.midY)) }) ?? screens.indices.first else { return nil }
        if next, screens.count < 2 { return nil }
        return global(screens[next ? (i + 1) % screens.count : i].visibleFrame)
    }

    /// Halves, fill, centre, the other display, full screen, minimise, close. Calls: AX, target, space.
    static func window(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        let (w, _) = try await window(), what = a.text("do")
        func flag(_ name: String, _ on: Bool) async throws -> Bool {
            AXUIElementSetAttributeValue(w, name as CFString, on as CFBoolean)
            for _ in 0..<40 where AX.bool(w, name) != on { try await Task.sleep(nanoseconds: 50_000_000) }
            return AX.bool(w, name) == on
        }
        if let r = a["frame"], case .array(let n) = r {  // undo
            let v = n.compactMap { if case .number(let x) = $0 { return x }; return nil }
            guard v.count == 4 else { throw DirectError(code: "failed") }
            place(w, CGRect(x: v[0], y: v[1], width: v[2], height: v[3]))
            return (["done": .bool(true)], nil)
        }
        switch what {
        case "fullscreen": return (["done": .bool(try await flag("AXFullScreen", true))], DirectUndo("window", ["do": .string("unfullscreen")]))
        case "unfullscreen": return (["done": .bool(try await flag("AXFullScreen", false))], DirectUndo("window", ["do": .string("fullscreen")]))
        case "minimise": return (["done": .bool(try await flag(kAXMinimizedAttribute as String, true))], nil)
        case "close":
            guard let b = AX.element(w, kAXCloseButtonAttribute as String) else { throw DirectError.notSupported }
            AXUIElementPerformAction(b, kAXPressAction as CFString)
            for _ in 0..<30 where AX.ask(w, kAXRoleAttribute as String).1 == .success { try await Task.sleep(nanoseconds: 50_000_000) }
            if AX.ask(w, kAXRoleAttribute as String).1 == .success { throw DirectError(code: "failed", data: ["say": .string("The window is asking something before it closes. Have a look.")]) }
            return (["done": .bool(true)], nil)
        default: break
        }
        guard let f = AX.frame(w), let v = await space(for: f, next: what == "next display") else {
            throw DirectError(code: "failed", data: ["say": .string(what == "next display" ? "There is only one screen." : "I can't move that window.")])
        }
        if AX.bool(w, "AXFullScreen") == true { throw DirectError(code: "failed", data: ["say": .string("The window is in full screen. Say \u{201C}exit full screen\u{201D} first.")]) }
        let to = what == "next display" ? target("centre", in: v, now: f) : target(what, in: v, now: f)
        guard let to else { throw DirectError.notSupported }
        place(w, to)
        // Some windows have a smallest size (Terminal goes in steps of a line): where it is counts, not the last point.
        let now = AX.frame(w) ?? f
        let there = abs(now.minX - to.minX) < 40 && abs(now.minY - to.minY) < 40 && now != f || abs(now.midX - to.midX) < 40 && abs(now.midY - to.midY) < 40
        return (["done": .bool(there)], DirectUndo("window", ["frame": .array([f.minX, f.minY, f.width, f.height].map { .number(Double($0)) })]))
    }

    // MARK: - tabs

    /// The tab buttons of a browser's front window. Calls: AX.
    private static func tabs(_ w: AXUIElement) -> [AXUIElement] {
        var queue = [(w, 0)], end = ProcessInfo.processInfo.systemUptime + 0.25
        while !queue.isEmpty, ProcessInfo.processInfo.systemUptime < end {
            let (el, depth) = queue.removeFirst()
            let kids = AX.children(el)
            if AX.string(el, kAXRoleAttribute as String) == (kAXTabGroupRole as String) {
                let found = kids.filter { AX.string($0, kAXRoleAttribute as String) == (kAXRadioButtonRole as String) }
                if !found.isEmpty { return found }
                end = min(end, ProcessInfo.processInfo.systemUptime + 0.1)
            }
            if depth < 7, AX.string(el, kAXRoleAttribute as String) != "AXWebArea" { queue += kids.map { ($0, depth + 1) } }
        }
        return []
    }

    /// New, close, reopen, next, previous, or the n-th tab (9: the last), with the shortcuts every browser and the Finder share, and only
    /// when the front window has tabs. Calls: tabs, InputSynth.key.
    static func tab(_ a: [String: JSONValue]) async throws -> DirectOutcome {
        let (w, pid) = try await window(), before = tabs(w)
        let bundle = NSRunningApplication(processIdentifier: pid)?.bundleIdentifier ?? ""
        let browser = ChromiumBrowsers.contains(bundleId: bundle) || ["com.apple.Safari", "org.mozilla.firefox"].contains(bundle)
        guard browser || !before.isEmpty else { throw DirectError.notSupported }
        let title = AX.string(w, kAXTitleAttribute as String), n = a.number("do").map { Int($0) }
        if let n, before.count > 1, n != 9, n > before.count { throw DirectError(code: "failed", data: ["say": .string("There are only \(before.count) tabs open.")]) }
        let key = n.map { "cmd+\($0)" } ?? ["new": "cmd+t", "close": "cmd+w", "reopen": "cmd+shift+t", "next": "ctrl+tab", "previous": "ctrl+shift+tab"][a.text("do")]
        guard let key else { throw DirectError.notSupported }
        if a.text("do") == "close", before.count == 1 { throw DirectError(code: "failed", data: ["say": .string("That is the last tab, and closing it closes the window. Say \u{201C}close this window\u{201D} if you want that.")]) }
        await MainActor.run { _ = InputSynth.key(key) }
        // Something about the tabs or the page's title is different, or it was the only tab there is to go to.
        for _ in 0..<30 {
            try await Task.sleep(nanoseconds: 50_000_000)
            if tabs(w).count != before.count || AX.string(w, kAXTitleAttribute as String) != title { return (["done": .bool(true)], undo(a.text("do"))) }
        }
        return (["done": .bool(n != nil || before.count == 1 || before.isEmpty)], nil)
    }

    private static func undo(_ what: String) -> DirectUndo? {
        ["new": "close", "close": "reopen", "next": "previous", "previous": "next"][what].map { DirectUndo("tab", ["do": .string($0)]) }
    }
}
