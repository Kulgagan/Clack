// AppMatch.swift (ClackCore): which app or website an [OPEN:...] means.
//
// Calls: Foundation only.
// Needs: nothing; the app names to choose from come from Control/QuickActions.swift (the .app bundles
//     in the Applications folders).
// Used by: Control/QuickActions.swift (action.request kind "open"), ClackTests/CoreTests.swift.

import Foundation

/// Spoken app names and websites, matched to an installed app or an http(s) URL. Pure, so it is unit tested.
public enum AppMatch {
    /// Names people say for apps whose bundle name differs, or that several apps could match. Keys are
    /// `key(_:)` forms. Calls: nothing. Needs: nothing.
    public static let aliases: [String: String] = [
        "calendar": "com.apple.iCal", "ical": "com.apple.iCal", "reminders": "com.apple.reminders",
        "notes": "com.apple.Notes", "mail": "com.apple.mail", "email": "com.apple.mail",
        "messages": "com.apple.MobileSMS", "imessage": "com.apple.MobileSMS", "music": "com.apple.Music",
        "itunes": "com.apple.Music", "photos": "com.apple.Photos", "maps": "com.apple.Maps", "safari": "com.apple.Safari",
        "finder": "com.apple.finder", "facetime": "com.apple.FaceTime", "contacts": "com.apple.AddressBook",
        "appstore": "com.apple.AppStore", "settings": "com.apple.systempreferences",
        "systemsettings": "com.apple.systempreferences", "systempreferences": "com.apple.systempreferences",
        "terminal": "com.apple.Terminal", "preview": "com.apple.Preview", "textedit": "com.apple.TextEdit",
        "chrome": "com.google.Chrome", "googlechrome": "com.google.Chrome", "vscode": "com.microsoft.VSCode",
        "activitymonitor": "com.apple.ActivityMonitor", "calculator": "com.apple.calculator", "books": "com.apple.iBooksX",
        "tv": "com.apple.TV", "appletv": "com.apple.TV", "podcasts": "com.apple.podcasts", "weather": "com.apple.weather",
        "clock": "com.apple.clock", "freeform": "com.apple.freeform", "news": "com.apple.news",
    ]

    /// System Settings panes that open directly ("Bluetooth settings", "Settings > Sound"), so a setting is one
    /// click away instead of three. Keys are `key(_:)` forms; values are the panes' bundle ids (macOS 13+).
    /// Calls: nothing. Needs: nothing.
    public static let panes: [String: String] = [
        "wifi": "com.apple.wifi-settings-extension", "bluetooth": "com.apple.BluetoothSettings",
        "network": "com.apple.Network-Settings.extension", "vpn": "com.apple.NetworkExtensionSettingsUI.NESettingsUIExtension",
        "notifications": "com.apple.Notifications-Settings.extension", "sound": "com.apple.Sound-Settings.extension",
        "focus": "com.apple.Focus-Settings.extension", "donotdisturb": "com.apple.Focus-Settings.extension",
        "screentime": "com.apple.Screen-Time-Settings.extension", "general": "com.apple.systempreferences.GeneralSettings",
        "appearance": "com.apple.Appearance-Settings.extension", "darkmode": "com.apple.Appearance-Settings.extension",
        "accessibility": "com.apple.Accessibility-Settings.extension", "controlcenter": "com.apple.ControlCenter-Settings.extension",
        "siri": "com.apple.Siri-Settings.extension", "desktop": "com.apple.Desktop-Settings.extension",
        "dock": "com.apple.Desktop-Settings.extension", "desktopdock": "com.apple.Desktop-Settings.extension",
        "displays": "com.apple.Displays-Settings.extension", "display": "com.apple.Displays-Settings.extension",
        "nightshift": "com.apple.Displays-Settings.extension", "wallpaper": "com.apple.Wallpaper-Settings.extension",
        "battery": "com.apple.Battery-Settings.extension", "lockscreen": "com.apple.Lock-Screen-Settings.extension",
        "touchid": "com.apple.Touch-ID-Settings.extension", "usersgroups": "com.apple.Users-Groups-Settings.extension",
        "privacysecurity": "com.apple.settings.PrivacySecurity.extension", "privacy": "com.apple.settings.PrivacySecurity.extension",
        "keyboard": "com.apple.Keyboard-Settings.extension", "mouse": "com.apple.Mouse-Settings.extension",
        "trackpad": "com.apple.Trackpad-Settings.extension", "printersscanners": "com.apple.Print-Scan-Settings.extension",
        "softwareupdate": "com.apple.Software-Update-Settings.extension", "storage": "com.apple.settings.Storage",
        "datetime": "com.apple.Date-Time-Settings.extension", "languageregion": "com.apple.Localization-Settings.extension",
        "loginitems": "com.apple.LoginItems-Settings.extension", "sharing": "com.apple.Sharing-Settings.extension",
        "about": "com.apple.SystemProfiler.AboutExtension", "spotlight": "com.apple.Spotlight-Settings.extension",
    ]

    /// The System Settings pane a target names, as the URL that opens it: "Bluetooth settings",
    /// "System Settings > Sound". nil for anything that does not say it is a setting. Calls: key.
    public static func settingsURL(_ target: String) -> URL? {
        let words = target.lowercased().split(whereSeparator: { !$0.isLetter && !$0.isNumber && $0 != "-" }).map(String.init)
        let marks: Set<String> = ["settings", "setting", "preferences", "system", "pane", "the", "my", "open"]
        guard words.contains(where: { $0.hasPrefix("setting") || $0 == "preferences" }) else { return nil }
        let name = words.filter { !marks.contains($0) }.joined().filter { $0.isLetter || $0.isNumber }
        return panes[name].flatMap { URL(string: "x-apple.systempreferences:\($0)") }
    }

    /// What a pane's window is called, reduced to letters and digits: "Wi-Fi" -> "wifi". The longest key for its bundle id
    /// ("donotdisturb" and "focus" both open Focus) would be wrong, so the few with two names are listed. nil for a pane
    /// that is not known. Calls: nothing.
    public static func paneName(_ url: URL) -> String? {
        let id = url.absoluteString.replacingOccurrences(of: "x-apple.systempreferences:", with: "")
        let known = ["com.apple.Focus-Settings.extension": "focus", "com.apple.Appearance-Settings.extension": "appearance",
                     "com.apple.Desktop-Settings.extension": "desktopdock", "com.apple.Displays-Settings.extension": "displays",
                     "com.apple.settings.PrivacySecurity.extension": "privacysecurity", "com.apple.LoginItems-Settings.extension": "loginitems",
                     "com.apple.Siri-Settings.extension": "siri", "com.apple.Touch-ID-Settings.extension": "touchid"]
        return known[id] ?? panes.first { $0.value == id }?.key
    }

    /// A name reduced to lowercase letters and digits, without "the", "my", "app" or ".app":
    /// "my System Settings app" -> "systemsettings". Calls: nothing. Needs: nothing.
    public static func key(_ name: String) -> String {
        var s = name.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
        if s.hasSuffix(".app") { s = String(s.dropLast(4)) }
        var words = s.split(whereSeparator: { $0 == " " || $0 == "\t" }).map(String.init)
        while let w = words.first, ["the", "my", "your", "open"].contains(w), words.count > 1 { words.removeFirst() }
        if words.count > 1, words.last == "app" || words.last == "application" { words.removeLast() }
        return words.joined().filter { $0.isLetter || $0.isNumber }
    }

    /// The best match for `query` among app names (bundle names without ".app"), or nil: the same name, then
    /// the shortest name that starts with it, then the shortest that contains it, then the longest name the
    /// query contains ("spotify music" -> Spotify). Fuzzy steps need at least 3 letters.
    /// Calls: key. Needs: nothing.
    public static func best(_ query: String, among names: [String], exactOnly: Bool = false) -> Int? {
        let q = key(query)
        guard !q.isEmpty else { return nil }
        let keys = names.map(key)
        if let i = keys.firstIndex(of: q) { return i }
        guard !exactOnly, q.count >= 3 else { return nil }
        /// The index with the smallest (or largest) key length among those that pass. Calls: nothing.
        func pick(_ ok: (String) -> Bool, longest: Bool = false) -> Int? {
            let hits = keys.indices.filter { !keys[$0].isEmpty && ok(keys[$0]) }
            return longest ? hits.max { keys[$0].count < keys[$1].count } : hits.min { keys[$0].count < keys[$1].count }
        }
        return pick { $0.hasPrefix(q) } ?? pick { $0.contains(q) } ?? pick({ $0.count >= 4 && q.contains($0) }, longest: true)
    }

    /// An http(s) URL for a website target ("https://github.com", "github.com/apple"), or nil for app names
    /// and any other scheme. A bare "name.app" also passes, so callers try an exact app name first.
    /// Calls: URL. Needs: nothing.
    public static func webURL(_ target: String) -> URL? {
        let s = target.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty, !s.contains(" ") else { return nil }
        let lower = s.lowercased()
        if lower.hasPrefix("http://") || lower.hasPrefix("https://") {
            guard let u = URL(string: s), u.host != nil else { return nil }
            return u
        }
        // A bare domain: labels joined by dots, ending in a 2 to 12 letter top-level domain.
        let host = lower.split(separator: "/", maxSplits: 1).first.map(String.init) ?? lower
        let labels = host.split(separator: ".", omittingEmptySubsequences: false)
        guard labels.count >= 2, labels.allSatisfy({ !$0.isEmpty && $0.allSatisfy { $0.isLetter || $0.isNumber || $0 == "-" } }),
              let tld = labels.last, (2...12).contains(tld.count), tld.allSatisfy({ $0.isLetter }) else { return nil }
        return URL(string: "https://" + s)
    }
}
