// Scene3DPanel.swift: the 3D model panel (scene.show / scene.focus).
//
// Calls: WebPanel (loads clack://local/scene3d.html; Three.js runs in Resources/web/scene3d.html), WebAssets.jsString.
// Needs: validated scene JSON from the brain (brain/clack_brain/scene3d/validate.py).
// Used by: Overlay/OverlayManager.swift (showScene, focusScene; forwards part clicks and close).

import AppKit

// MARK: - 3D scene panel (BUILD.md 14.5)

/// 3D model panel (scene.show): a resizable panel running scene3d.html (Three.js, orbit controls).
/// Calls: WebPanel. Needs: scene JSON from the brain.
final class Scene3DPanel: WebPanel {
    private(set) var sceneId: String?
    var onPartClicked: ((String, String) -> Void)?
    var onClosed: ((String) -> Void)?

    /// Load scene3d.html. Calls: WebPanel.init. Needs: nothing.
    init() {
        super.init(page: "scene3d.html", size: NSSize(width: 640, height: 480))
        title = "Clack 3D"
        minSize = NSSize(width: 360, height: 280)
    }

    /// Load a scene (window.scene3d.load) and show the panel top-right. Calls: call. Needs: scene JSON (scene3d/validate.py output).
    func show(sceneId: String, sceneJSON: String) {
        self.sceneId = sceneId
        call("window.scene3d.load(\(sceneJSON), \(WebAssets.jsString(sceneId)))")
        if !isVisible {
            if let s = NSScreen.main {
                let f = s.visibleFrame
                setFrameOrigin(NSPoint(x: f.maxX - frame.width - 30, y: f.maxY - frame.height - 30))
            }
            orderFrontRegardless()
        }
    }

    /// Highlight a part and move the camera (window.scene3d.focus). Calls: call. Needs: a part id.
    func focus(partId: String) { call("window.scene3d.focus(\(WebAssets.jsString(partId)))") }

    /// Messages from scene3d.html: part_clicked (asks the brain about the part), close. Calls: onPartClicked, close. Needs: nothing.
    override func received(_ type: String, _ body: [String: Any]) {
        switch type {
        case "part_clicked":
            if let pid = body["partId"] as? String, let sid = sceneId { onPartClicked?(sid, pid) }
        case "close":
            close()
        default: break
        }
    }

    /// Close and report ui.scene_closed. Calls: onClosed. Needs: nothing.
    override func close() {
        super.close()
        if let sid = sceneId { onClosed?(sid) }
    }
}
