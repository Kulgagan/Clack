// ChromiumBrowsers.swift (ClackCore): which apps are Chromium browsers, for the insert method choice.
//
// Calls: nothing (pure, unit tested).
// Needs: a bundle identifier.
// Used by: AX/TextInserter.swift (paste instead of AX into a Chromium browser's own text fields),
//     ClackTests/CoreTests.swift.

/// Chromium browsers by bundle id prefix (BUILD.md 15.5). Their own UI (the address bar, the find bar)
/// is made of views Textfields: an AX insert there changes the text but skips the omnibox's
/// autocomplete, so Return acts on stale suggestions and seems to do nothing for a while.
public enum ChromiumBrowsers {
    /// Prefixes so the beta / dev / canary / nightly channels match too.
    static let prefixes = [
        "com.google.Chrome",       // Chrome, Beta, Dev, Canary
        "org.chromium.Chromium",
        "com.brave.Browser",       // Brave, Beta, Nightly
        "com.microsoft.edgemac",   // Edge, Beta, Dev, Canary
        "company.thebrowser.",     // Arc, Dia
        "com.vivaldi.Vivaldi",
        "com.operasoftware.Opera", // Opera, GX
    ]

    /// True if the bundle id belongs to a Chromium browser. Calls: nothing. Needs: nothing.
    public static func contains(bundleId: String) -> Bool {
        prefixes.contains { bundleId.hasPrefix($0) }
    }
}
