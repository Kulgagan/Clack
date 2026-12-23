// swift-tools-version:5.10
// Clack shell. Built with SwiftPM (no Xcode project): only the Command Line
// Tools are installed on the build machine. scripts/build_app.sh assembles and
// signs Clack.app. Pure, testable logic lives in the ClackCore target.
// SwiftPM manifest: a pure ClackCore library (Clack/Core, unit tested), the Clack app
// executable, and the ClackTests target. macOS 14.2+ only; links AppKit, WebKit,
// ScreenCaptureKit, Vision (screen text), EventKit (calendar and reminders), CoreAudio and CoreWLAN (volume, Wi-Fi), AVFoundation, ApplicationServices (Accessibility), Carbon (keyboard
// layouts) and IOKit (Input Monitoring check).
// Used by: shell/scripts/build_app.sh (swift build) and `swift test`.
import PackageDescription

let package = Package(
    name: "Clack",
    platforms: [.macOS("14.2")],
    targets: [
        .target(
            name: "ClackCore",
            path: "Clack/Core"
        ),
        .executableTarget(
            name: "Clack",
            dependencies: ["ClackCore"],
            path: "Clack",
            exclude: ["Core", "Resources", "Info.plist", "Clack.entitlements"],
            linkerSettings: [
                .linkedFramework("AppKit"),
                .linkedFramework("WebKit"),
                .linkedFramework("ScreenCaptureKit"),
                .linkedFramework("Vision"),
                .linkedFramework("AVFoundation"),
                .linkedFramework("ApplicationServices"),
                .linkedFramework("Carbon"),
                .linkedFramework("IOKit"),
                .linkedFramework("EventKit"),
                .linkedFramework("CoreAudio"),
                .linkedFramework("AudioToolbox"),
                .linkedFramework("CoreWLAN"),
            ]
        ),
        .testTarget(
            name: "ClackTests",
            dependencies: ["ClackCore"],
            path: "ClackTests"
        ),
    ]
)
