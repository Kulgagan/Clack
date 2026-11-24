// main.swift: process entry point for the Sidekick menu bar app.
//
// Calls: NSApplication.shared, AppDelegate (App/AppDelegate.swift), app.run().
// Needs: macOS AppKit; .accessory activation policy keeps it out of the Dock (LSUIElement).
// Used by: the Sidekick executable target (Package.swift).

import AppKit

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)  // menu bar app (LSUIElement)
app.run()
