import Foundation
import Testing
@testable import ClackCore

// MARK: - UVSyncProgress (the downloadable app's first-launch "Engine" bar)

@Suite struct UVSyncProgressTests {
    /// The start of a real first-launch `uv sync` (2026-11-27), shortened.
    let start = [
        "Downloading cpython-3.12.16-macos-aarch64-none (download) (25.3MiB)",
        " Downloaded cpython-3.12.16-macos-aarch64-none (download)",
        "Using CPython 3.12.16",
        "Creating virtual environment at: /Users/me/Library/Application Support/Clack/brain-venv",
        "   Building clack-brain @ file:///Applications/Clack.app/Contents/Resources/brain",
        "Downloading torch (132.1MiB)",
        "Downloading numpy (5.3MiB)",
        "Downloading mlx-metal (74.5MiB)",
    ]

    @Test func sizesUseBinaryUnits() {
        #expect(UVSyncProgress.parseSize("132.1MiB") == Int(132.1 * 1_048_576))
        #expect(UVSyncProgress.parseSize("1.1GiB") == Int(1.1 * 1_073_741_824))
        #expect(UVSyncProgress.parseSize("830KiB") == 830 * 1024)
        #expect(UVSyncProgress.parseSize("12B") == 12)
        #expect(UVSyncProgress.parseSize("lots") == nil)
    }

    @Test func nothingToDoShowsNothing() {
        var p = UVSyncProgress()
        p.feed("Checked 150 packages in 17ms")
        #expect(!p.hasWork)
        #expect(p.totalBytes == 0)
    }

    @Test func pythonDownloadsFirstWithoutAPercentage() {
        var p = UVSyncProgress()
        p.feed(start[0])
        #expect(p.hasWork && p.downloadingPython)
        #expect(p.step().state == "downloading")
        #expect(p.step().fraction == nil)
        #expect(p.summary == "Downloading the engine")
        p.feed(start[1])
        #expect(!p.downloadingPython)
        #expect(p.fraction == 0)  // not "everything announced has landed"
    }

    @Test func announcedDownloadsMakeTheTotal() {
        var p = UVSyncProgress()
        start.forEach { p.feed($0) }
        #expect(p.hasWork)
        let mib = 1_048_576.0
        #expect(p.totalBytes == Int(132.1 * mib) + Int(5.3 * mib) + Int(74.5 * mib))  // Python left out
        #expect(p.landedBytes == 0)
        #expect(p.step().state == "downloading")
        #expect(p.step().totalBytes == p.totalBytes)
        #expect(p.summary.hasPrefix("Downloading the engine \u{00B7} "))
    }

    @Test func diskWritesMoveTheBarBetweenLandedAndTheCap() {
        var p = UVSyncProgress()
        start.forEach { p.feed($0) }
        p.feed(" Downloaded numpy")
        let landed = p.fraction
        #expect(landed > 0 && abs(landed - Double(p.landedBytes) / Double(p.totalBytes)) < 1e-9)
        p.setWritten(Int(Double(p.totalBytes) * UVSyncProgress.writeRatio * 0.5))
        #expect(abs(p.fraction - 0.5) < 1e-9)  // half the expected writes: half way
        p.setWritten(p.totalBytes * 100)       // far more than expected: held at the cap
        #expect(p.fraction == UVSyncProgress.cap)
        #expect(p.summary == "Downloading the engine \u{00B7} 97%")
    }

    @Test func pythonsOwnWritesDoNotFillTheBar() {
        // As on a real first launch: Python unpacks (~70 MB written), then packages are announced one by one.
        var p = UVSyncProgress()
        start.prefix(5).forEach { p.feed($0) }
        p.setWritten(70_000_000)
        p.feed("Downloading networkx (2.0MiB)")  // a tiny total at first
        #expect(p.fraction == 0)
        start.suffix(3).forEach { p.feed($0) }
        p.setWritten(70_000_000 + Int(Double(p.totalBytes) * UVSyncProgress.writeRatio * 0.25))
        #expect(abs(p.fraction - 0.25) < 1e-9)
    }

    @Test func theBarNeverMovesBack() {
        var p = UVSyncProgress()
        start.forEach { p.feed($0) }
        p.setWritten(Int(Double(p.totalBytes) * UVSyncProgress.writeRatio * 0.6))
        let before = p.fraction
        p.feed("Downloading scipy (19.5MiB)")  // a late announcement grows the total
        p.setWritten(10)                       // and an older write count arrives
        #expect(p.fraction == before)
    }

    @Test func downloadsDoneThenInstalledThenReady() {
        var p = UVSyncProgress()
        start.forEach { p.feed($0) }
        p.feed(" Downloaded torch")
        p.feed(" Downloaded numpy")
        p.feed(" Downloaded mlx-metal")
        #expect(p.landedBytes == p.totalBytes)
        #expect(p.fraction == UVSyncProgress.cap)  // everything landed, uv has not said so yet
        p.feed("Prepared 154 packages in 9.12s")
        #expect(p.step().state == "installing")
        #expect(p.summary == "Installing the engine")
        p.feed("Installed 150 packages in 562ms")
        p.feed(" + torch==2.15.0")
        p.finish()
        #expect(p.step().state == "ready")
        #expect(p.fraction == 1)
    }

    @Test func smallInstallsHaveNoBar() {
        var p = UVSyncProgress()
        p.feed("Uninstalled 1 package in 3ms")
        p.feed("Installed 2 packages in 40ms")
        #expect(p.hasWork)
        #expect(p.step().state == "installing")
        #expect(p.step().fraction == nil)
    }

    @Test func aFullDiskIsNoticed() {
        var p = UVSyncProgress()
        p.feed("  Caused by: failed to write to file `/x`: No space left on device (os error 28)")
        #expect(p.noSpace)
    }
}
