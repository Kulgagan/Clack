// main.swift: process entry point for the Clack menu bar app.
//
// Calls: NSApplication.shared, AppDelegate (App/AppDelegate.swift), app.run().
// Needs: macOS AppKit; .accessory activation policy keeps it out of the Dock (LSUIElement).
// Used by: the Clack executable target (Package.swift).

import AppKit

// Clack writes to processes it starts (its engine, osascript). If one of them is gone by then, the write has to fail with an error; by
// default macOS ends the writer instead, and Clack disappeared from the menu bar without a word.
signal(SIGPIPE, SIG_IGN)

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)  // menu bar app (LSUIElement)
app.run()
