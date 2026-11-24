// swift-tools-version:5.10
// Sidekick shell. Built with SwiftPM (no Xcode project): only the Command Line
// Tools are installed on the build machine. scripts/build_app.sh assembles and
// signs Sidekick.app. Pure, testable logic lives in the SidekickCore target.
// SwiftPM manifest: a pure SidekickCore library (Sidekick/Core, unit tested), the Sidekick app
// executable, and the SidekickTests target. macOS 14.2+ only; links AppKit, WebKit,
// ScreenCaptureKit, AVFoundation, ApplicationServices (Accessibility), Carbon (keyboard
// layouts) and IOKit (Input Monitoring check).
// Used by: shell/scripts/build_app.sh (swift build) and `swift test`.
import PackageDescription

let package = Package(
    name: "Sidekick",
    platforms: [.macOS("14.2")],
    targets: [
        .target(
            name: "SidekickCore",
            path: "Sidekick/Core"
        ),
        .executableTarget(
            name: "Sidekick",
            dependencies: ["SidekickCore"],
            path: "Sidekick",
            exclude: ["Core", "Resources", "Info.plist", "Sidekick.entitlements"],
            linkerSettings: [
                .linkedFramework("AppKit"),
                .linkedFramework("WebKit"),
                .linkedFramework("ScreenCaptureKit"),
                .linkedFramework("AVFoundation"),
                .linkedFramework("ApplicationServices"),
                .linkedFramework("Carbon"),
                .linkedFramework("IOKit"),
            ]
        ),
        .testTarget(
            name: "SidekickTests",
            dependencies: ["SidekickCore"],
            path: "SidekickTests"
        ),
    ]
)
