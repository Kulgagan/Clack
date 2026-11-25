// Messages.swift (ClackCore): Codable structs for every WebSocket message.
//
// Calls: Foundation Codable / JSONEncoder / JSONSerialization, JSONValue.
// Needs: brain/clack_brain/protocol.py as the source of truth (same field names, snake_case
//     on the wire via CodingKeys); fixtures in protocol/fixtures/ keep the two in sync.
// Used by: Bridge/BrainClient.swift (encode / decode), App/TurnController.swift and most of
//     App/, AX/, Overlay/, Control/ (build and read messages), ClackTests/CoreTests.swift.

import Foundation

// Codable mirror of brain/clack_brain/protocol.py (the source of truth).
// Every message type has a fixture in protocol/fixtures/ decoded by ClackTests.
// Geometry on the wire: display-local points, top-left origin, plus display_id.

// MARK: - Shared

/// Shared: a display's id, global frame and scale (sent in hello).
public struct DisplayInfo: Codable, Equatable, Sendable {
    public var id: UInt32
    public var frameGlobal: [Double]
    public var scale: Double
    enum CodingKeys: String, CodingKey { case id, frameGlobal = "frame_global", scale }
    /// Calls: nothing. Needs: nothing.
    public init(id: UInt32, frameGlobal: [Double], scale: Double) { self.id = id; self.frameGlobal = frameGlobal; self.scale = scale }
}

/// Shared: which permissions are granted (sent in hello). Built by App/Permissions.swift.
public struct PermissionsInfo: Codable, Equatable, Sendable {
    public var screen = false, mic = false, ax = false
    public var inputMonitoring = false
    enum CodingKeys: String, CodingKey { case screen, mic, ax, inputMonitoring = "input_monitoring" }
    /// Calls: nothing. Needs: nothing.
    public init(screen: Bool = false, mic: Bool = false, ax: Bool = false, inputMonitoring: Bool = false) {
        self.screen = screen; self.mic = mic; self.ax = ax; self.inputMonitoring = inputMonitoring
    }
    /// Missing keys default to false. Calls: Decoder. Needs: nothing.
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        screen = try c.decodeIfPresent(Bool.self, forKey: .screen) ?? false
        mic = try c.decodeIfPresent(Bool.self, forKey: .mic) ?? false
        ax = try c.decodeIfPresent(Bool.self, forKey: .ax) ?? false
        inputMonitoring = try c.decodeIfPresent(Bool.self, forKey: .inputMonitoring) ?? false
    }
}

/// Shared: frontmost app bundle id, name and pid.
public struct FrontApp: Codable, Equatable, Sendable {
    public var bundleId: String
    public var name: String
    public var pid: Int32
    enum CodingKeys: String, CodingKey { case bundleId = "bundle_id", name, pid }
    /// Calls: nothing. Needs: nothing.
    public init(bundleId: String = "", name: String = "", pid: Int32 = 0) { self.bundleId = bundleId; self.name = name; self.pid = pid }
}

/// Shared: the display a turn's screenshot comes from (id, size in points, scale).
public struct TurnDisplay: Codable, Equatable, Sendable {
    public var id: UInt32
    public var sizePt: [Double]
    public var scale: Double
    enum CodingKeys: String, CodingKey { case id, sizePt = "size_pt", scale }
    /// Calls: nothing. Needs: nothing.
    public init(id: UInt32, sizePt: [Double], scale: Double) { self.id = id; self.sizePt = sizePt; self.scale = scale }
}

/// Shared: the focused element at turn start. Built by AX/FocusedElement.swift.
public struct FocusedElementInfo: Codable, Equatable, Sendable {
    public var role: String
    public var isSecure: Bool
    public var appBundleId: String
    public var caretRectPt: [Double]?
    enum CodingKeys: String, CodingKey { case role, isSecure = "is_secure", appBundleId = "app_bundle_id", caretRectPt = "caret_rect_pt" }
    /// Calls: nothing. Needs: nothing.
    public init(role: String = "", isSecure: Bool = false, appBundleId: String = "", caretRectPt: [Double]? = nil) {
        self.role = role; self.isSecure = isSecure; self.appBundleId = appBundleId; self.caretRectPt = caretRectPt
    }
}

/// Shared: a base64 JPEG screenshot with its pixel size. Built from Capture/ScreenCapture.swift.
public struct ScreenImage: Codable, Equatable, Sendable {
    public var jpegB64: String
    public var wPx: Int
    public var hPx: Int
    enum CodingKeys: String, CodingKey { case jpegB64 = "jpeg_b64", wPx = "w_px", hPx = "h_px" }
    /// Calls: nothing. Needs: nothing.
    public init(jpegB64: String, wPx: Int, hPx: Int) { self.jpegB64 = jpegB64; self.wPx = wPx; self.hPx = hPx }
}

/// Shared: one Accessibility element. Built by AX/AXSnapshot.swift.
public struct AXElementInfo: Codable, Equatable, Sendable {
    public var id: Int
    public var role: String
    public var subrole: String
    public var title: String
    public var description: String
    public var value: String
    public var help: String
    public var frame: [Double]
    public var enabled: Bool
    /// Calls: nothing. Needs: nothing.
    public init(id: Int, role: String, subrole: String = "", title: String = "", description: String = "",
                value: String = "", help: String = "", frame: [Double], enabled: Bool = true) {
        self.id = id; self.role = role; self.subrole = subrole; self.title = title; self.description = description
        self.value = value; self.help = help; self.frame = frame; self.enabled = enabled
    }
}

/// Shared: a drawing shape in overlay.draw (circle, arrow, highlight, underline, box, badge).
public struct Shape: Codable, Equatable, Sendable {
    public var kind: String
    public var x: Double?, y: Double?, x1: Double?, y1: Double?, x2: Double?, y2: Double?
    public var n: Int?
}

/// Shared: where to place a card.
public struct Anchor: Codable, Equatable, Sendable {
    public var displayId: UInt32
    public var x: Double
    public var y: Double
    enum CodingKeys: String, CodingKey { case displayId = "display_id", x, y }
}

// MARK: - Shell -> Brain

/// A message the shell can send; `type` is its wire name. Calls: nothing. Needs: nothing.
public protocol ShellMessage: Encodable { static var type: String { get } }

/// Key used to read a message's type field. Calls: nothing. Needs: nothing.
private enum TypeKey: String, CodingKey { case type }

/// Encodes a message with its `type` field first.
/// Calls: JSONEncoder, JSONSerialization. Needs: a ShellMessage; used by BrainClient.send.
public func encodeShellMessage<M: ShellMessage>(_ m: M) throws -> Data {
    let body = try JSONEncoder().encode(m)
    guard var obj = try JSONSerialization.jsonObject(with: body) as? [String: Any] else { return body }
    obj["type"] = M.type
    return try JSONSerialization.data(withJSONObject: obj)
}

/// Shell -> brain on connect: version, displays, permissions. Sent by App/AppDelegate.swift.
public struct Hello: ShellMessage, Codable { public static let type = "hello"
    public var shellVersion: String; public var displays: [DisplayInfo]; public var permissions: PermissionsInfo
    enum CodingKeys: String, CodingKey { case shellVersion = "shell_version", displays, permissions }
    /// Calls: nothing. Needs: nothing.
    public init(shellVersion: String, displays: [DisplayInfo], permissions: PermissionsInfo) {
        self.shellVersion = shellVersion; self.displays = displays; self.permissions = permissions
    }
}

/// Shell -> brain when a chord goes down / typed box opens / part is clicked. Sent by App/TurnController.swift.
public struct TurnBegin: ShellMessage, Codable { public static let type = "turn.begin"
    public var turnId: String; public var mode: String; public var frontmostApp: FrontApp; public var windowTitle: String
    public var display: TurnDisplay; public var focusedElement: FocusedElementInfo
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", mode, frontmostApp = "frontmost_app", windowTitle = "window_title", display, focusedElement = "focused_element" }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, mode: String, frontmostApp: FrontApp, windowTitle: String, display: TurnDisplay, focusedElement: FocusedElementInfo) {
        self.turnId = turnId; self.mode = mode; self.frontmostApp = frontmostApp; self.windowTitle = windowTitle
        self.display = display; self.focusedElement = focusedElement
    }
}

/// Shell -> brain: the turn's screenshot. Sent by App/TurnController.swift.
public struct TurnScreenshot: ShellMessage, Codable { public static let type = "turn.screenshot"
    public var turnId: String; public var full: ScreenImage
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", full }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, full: ScreenImage) { self.turnId = turnId; self.full = full }
}

/// Shell -> brain: AX elements of the focused window. Sent by App/TurnController.swift.
public struct TurnAXSnapshot: ShellMessage, Codable { public static let type = "turn.ax_snapshot"
    public var turnId: String; public var elements: [AXElementInfo]
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", elements }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, elements: [AXElementInfo]) { self.turnId = turnId; self.elements = elements }
}

/// One line of text read off a screenshot, with its frame in display points (x, y, w, h).
public struct ScreenTextItem: Codable, Equatable, Sendable {
    public var text: String; public var frame: [Double]
    /// Calls: nothing. Needs: nothing.
    public init(text: String, frame: [Double]) { self.text = text; self.frame = frame }
}

/// Shell -> brain: the text on the turn's screenshot (Vision OCR), so points can snap to words on
/// diagrams, PDFs and images. Sent by App/TurnController.swift after the screenshot.
public struct TurnScreenText: ShellMessage, Codable { public static let type = "turn.screen_text"
    public var turnId: String; public var items: [ScreenTextItem]
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", items }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, items: [ScreenTextItem]) { self.turnId = turnId; self.items = items }
}

/// Shell -> brain: a classified mouse stroke made while talking.
public struct TurnStroke: ShellMessage, Codable { public static let type = "turn.stroke"
    public var turnId: String; public var points: [[Double]]; public var kind: String; public var bbox: [Double]
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", points, kind, bbox }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, points: [[Double]], kind: String, bbox: [Double]) { self.turnId = turnId; self.points = points; self.kind = kind; self.bbox = bbox }
}

/// Shell -> brain: text of a typed question.
public struct TurnText: ShellMessage, Codable { public static let type = "turn.text"
    public var turnId: String; public var text: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, text: String) { self.turnId = turnId; self.text = text }
}

/// Shell -> brain: chord released / cancelled / typed text submitted.
public struct TurnEnd: ShellMessage, Codable { public static let type = "turn.end"
    public var turnId: String; public var reason: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", reason }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, reason: String) { self.turnId = turnId; self.reason = reason }
}

/// Shell -> brain: a 3D part was clicked (from the 3D panel).
public struct PartClicked: ShellMessage, Codable { public static let type = "ui.part_clicked"
    public var turnId: String; public var sceneId: String; public var partId: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", sceneId = "scene_id", partId = "part_id" }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, sceneId: String, partId: String) { self.turnId = turnId; self.sceneId = sceneId; self.partId = partId }
}

/// Shell -> brain: the 3D panel was closed.
public struct SceneClosed: ShellMessage, Codable { public static let type = "ui.scene_closed"
    public var sceneId: String
    enum CodingKeys: String, CodingKey { case sceneId = "scene_id" }
    /// Calls: nothing. Needs: nothing.
    public init(sceneId: String) { self.sceneId = sceneId }
}

/// Shell -> brain: a card was closed.
public struct CardClosed: ShellMessage, Codable { public static let type = "ui.card_closed"
    public var cardId: String
    enum CodingKeys: String, CodingKey { case cardId = "card_id" }
    /// Calls: nothing. Needs: nothing.
    public init(cardId: String) { self.cardId = cardId }
}

/// Shell -> brain: Esc or a new chord while speaking.
public struct Interrupt: ShellMessage, Codable { public static let type = "interrupt"
    public var reason: String
    /// Calls: nothing. Needs: nothing.
    public init(reason: String) { self.reason = reason }
}

/// Shell -> brain: dictated text was inserted (ax or paste). Sent after AX/TextInserter.swift.
public struct DictationInserted: ShellMessage, Codable { public static let type = "dictation.inserted"
    public var turnId: String; public var text: String; public var method: String; public var elementRef: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text, method, elementRef = "element_ref" }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, text: String, method: String, elementRef: String) { self.turnId = turnId; self.text = text; self.method = method; self.elementRef = elementRef }
}

/// Shell -> brain: the user edited inserted text (from AX/EditWatcher.swift).
public struct DictationEditObserved: ShellMessage, Codable { public static let type = "dictation.edit_observed"
    public var turnId: String; public var inserted: String; public var now: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", inserted, now }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, inserted: String, now: String) { self.turnId = turnId; self.inserted = inserted; self.now = now }
}

/// Shell -> brain: outcome of a draft insert.
public struct InsertResult: ShellMessage, Codable { public static let type = "insert.result"
    public var turnId: String; public var ok: Bool; public var method: String; public var error: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", ok, method, error }
    /// Calls: nothing. Needs: nothing.
    public init(turnId: String, ok: Bool, method: String, error: String? = nil) { self.turnId = turnId; self.ok = ok; self.method = method; self.error = error }
}

/// Shell -> brain: change a setting (e.g. profile from the menu bar).
public struct SettingsChanged: ShellMessage, Codable { public static let type = "settings.changed"
    public var key: String; public var value: JSONValue
    /// Calls: nothing. Needs: nothing.
    public init(key: String, value: JSONValue) { self.key = key; self.value = value }
}

/// Shell -> brain: answer to an agent permission prompt (once / always / deny).
public struct PermissionResponse: ShellMessage, Codable { public static let type = "permission.response"
    public var requestId: String; public var decision: String
    enum CodingKeys: String, CodingKey { case requestId = "request_id", decision }
    /// Calls: nothing. Needs: nothing.
    public init(requestId: String, decision: String) { self.requestId = requestId; self.decision = decision }
}

/// Shell -> brain: reply to capture.request (agent screenshot and AX elements).
public struct CaptureResult: ShellMessage, Codable, Sendable { public static let type = "capture.result"
    public var requestId: String; public var display: TurnDisplay?; public var full: ScreenImage?
    public var elements: [AXElementInfo]; public var frontmostApp: FrontApp; public var windowTitle: String; public var error: String?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", display, full, elements, frontmostApp = "frontmost_app", windowTitle = "window_title", error }
    /// Calls: nothing. Needs: nothing.
    public init(requestId: String, display: TurnDisplay?, full: ScreenImage?, elements: [AXElementInfo], frontmostApp: FrontApp, windowTitle: String, error: String? = nil) {
        self.requestId = requestId; self.display = display; self.full = full; self.elements = elements
        self.frontmostApp = frontmostApp; self.windowTitle = windowTitle; self.error = error
    }
}

/// Shell -> brain: outcome of a drive.action (from Control/DriveSession.swift).
public struct DriveResult: ShellMessage, Codable { public static let type = "drive.result"
    public var requestId: String; public var ok: Bool; public var method: String; public var error: String?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", ok, method, error }
    /// Calls: nothing. Needs: nothing.
    public init(requestId: String, ok: Bool, method: String, error: String? = nil) { self.requestId = requestId; self.ok = ok; self.method = method; self.error = error }
}

/// Shell -> brain: the user took over (Esc, mouse moved, talk chord).
public struct DriveKilled: ShellMessage, Codable { public static let type = "drive.killed"
    public var reason: String
    /// Calls: nothing. Needs: nothing.
    public init(reason: String) { self.reason = reason }
}

/// Shell -> brain: job card buttons (stop, retry, follow_up).
public struct JobControl: ShellMessage, Codable { public static let type = "job.control"
    public var jobId: String; public var action: String; public var text: String
    enum CodingKeys: String, CodingKey { case jobId = "job_id", action, text }
    /// Calls: nothing. Needs: nothing.
    public init(jobId: String, action: String, text: String = "") { self.jobId = jobId; self.action = action; self.text = text }
    /// Missing text defaults to "". Calls: Decoder. Needs: nothing.
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        jobId = try c.decode(String.self, forKey: .jobId); action = try c.decode(String.self, forKey: .action)
        text = try c.decodeIfPresent(String.self, forKey: .text) ?? ""
    }
}

/// Wire type -> struct for every shell message (used by the fixture tests). Calls: nothing. Needs: nothing.
public let shellMessageTypes: [String: Decodable.Type] = [
    Hello.type: Hello.self, TurnBegin.type: TurnBegin.self, TurnScreenshot.type: TurnScreenshot.self,
    TurnAXSnapshot.type: TurnAXSnapshot.self, TurnScreenText.type: TurnScreenText.self,
    TurnStroke.type: TurnStroke.self, TurnText.type: TurnText.self,
    TurnEnd.type: TurnEnd.self, PartClicked.type: PartClicked.self, SceneClosed.type: SceneClosed.self,
    CardClosed.type: CardClosed.self, Interrupt.type: Interrupt.self, DictationInserted.type: DictationInserted.self,
    DictationEditObserved.type: DictationEditObserved.self, InsertResult.type: InsertResult.self,
    SettingsChanged.type: SettingsChanged.self, PermissionResponse.type: PermissionResponse.self,
    CaptureResult.type: CaptureResult.self, DriveResult.type: DriveResult.self, DriveKilled.type: DriveKilled.self,
    JobControl.type: JobControl.self,
]

// MARK: - Brain -> Shell

/// Brain -> shell: reply to hello (version, profile, loaded models, engine). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct HelloAck: Codable, Sendable { public var brainVersion: String; public var profile: String; public var modelsLoaded: [String]; public var engine: String
    enum CodingKeys: String, CodingKey { case brainVersion = "brain_version", profile, modelsLoaded = "models_loaded", engine }
}
/// Brain -> shell: state for the menu bar and buddy (idle, listening, thinking, speaking, loading, error). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct StatusMsg: Codable, Sendable { public var state: String; public var detail: String? }
/// Brain -> shell: partial or final transcript (stt.partial / stt.final). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct SttText: Codable, Sendable { public var turnId: String; public var text: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text }
}
/// Brain -> shell: caption text of sentence idx. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct AssistantSentence: Codable, Sendable { public var turnId: String; public var idx: Int; public var text: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, text }
}
/// Brain -> shell: sentence idx started playing (releases its overlays). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct SentenceStart: Codable, Sendable { public var turnId: String; public var idx: Int
    /// When each word of the caption starts (ms after this message) and the audio's length; nil without a voice.
    public var wordMs: [Int]?; public var durationMs: Int?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, wordMs = "word_ms", durationMs = "duration_ms" }
}
/// Brain -> shell: a turn reference (speech.done, overlay.clear). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct TurnRef: Codable, Sendable { public var turnId: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id" }
}
/// Brain -> shell: fly the buddy to a point when sentence idx starts. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct OverlayPoint: Codable, Sendable { public var turnId: String; public var idx: Int; public var displayId: UInt32
    public var x: Double; public var y: Double; public var label: String; public var snapped: Bool
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, displayId = "display_id", x, y, label, snapped }
}
/// Brain -> shell: draw a shape when sentence idx starts. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct OverlayDraw: Codable, Sendable { public var turnId: String; public var idx: Int; public var displayId: UInt32
    public var shape: Shape; public var label: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, displayId = "display_id", shape, label }
}
/// Brain -> shell: show a card. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct CardShow: Codable, Sendable { public var turnId: String; public var idx: Int; public var cardId: String
    public var title: String; public var body: String; public var anchor: Anchor?; public var kind: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, cardId = "card_id", title, body, anchor, kind }
}
/// Brain -> shell: open the 3D panel with a scene. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct SceneShow: Codable, Sendable { public var sceneId: String; public var scene: JSONValue
    enum CodingKeys: String, CodingKey { case sceneId = "scene_id", scene }
}
/// Brain -> shell: highlight a part in the 3D panel. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct SceneFocus: Codable, Sendable { public var sceneId: String; public var partId: String
    enum CodingKeys: String, CodingKey { case sceneId = "scene_id", partId = "part_id" }
}
/// Brain -> shell: open the diagram panel with a laid-out flowchart when sentence idx starts ([DIAGRAM]).
/// The whole frame is kept as `payload` for diagram.html, which draws the boxes and routes the brain placed
/// (brain/clack_brain/diagram/layout.py). Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct DiagramShow: Decodable, Sendable {
    public var turnId: String; public var idx: Int; public var diagramId: String; public var title: String
    public var width: Double; public var height: Double; public var shape: String; public var payload: JSONValue
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, diagramId = "diagram_id", title, width, height, shape }
    /// The fields Swift needs, plus the whole object for the page. Calls: Decoder, JSONValue. Needs: nothing.
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        turnId = try c.decode(String.self, forKey: .turnId); idx = try c.decode(Int.self, forKey: .idx)
        diagramId = try c.decode(String.self, forKey: .diagramId)
        title = try c.decodeIfPresent(String.self, forKey: .title) ?? ""
        width = try c.decode(Double.self, forKey: .width); height = try c.decode(Double.self, forKey: .height)
        shape = try c.decodeIfPresent(String.self, forKey: .shape) ?? ""  // lanes / flow: a [MAP] process map
        payload = try JSONValue(from: d)
    }
}
/// Brain -> shell: highlight a box of the open diagram and send the buddy to it when sentence idx starts
/// ([FOCUS]). Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct DiagramFocus: Codable, Sendable { public var turnId: String; public var idx: Int; public var diagramId: String; public var nodeId: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, diagramId = "diagram_id", nodeId = "node_id" }
}
/// Brain -> shell: insert text into the focused field (dictation or draft). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct InsertText: Codable, Sendable { public var turnId: String; public var text: String; public var purpose: String; public var allowNewlines: Bool?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text, purpose, allowNewlines = "allow_newlines" }
}
/// Brain -> shell: an error to show. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct ErrorMsg: Codable, Sendable { public var code: String; public var message: String; public var turnId: String?
    enum CodingKeys: String, CodingKey { case code, message, turnId = "turn_id" }
}
/// Brain -> shell: show an agent permission prompt. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct PermissionRequest: Codable, Sendable { public var requestId: String; public var title: String; public var detail: String; public var allowAlways: Bool
    enum CodingKeys: String, CodingKey { case requestId = "request_id", title, detail, allowAlways = "allow_always" }
}
/// Brain -> shell: a request reference (permission.dismiss). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct RequestRef: Codable, Sendable { public var requestId: String
    enum CodingKeys: String, CodingKey { case requestId = "request_id" }
}
/// Brain -> shell: take a screenshot + AX snapshot for the agent. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct CaptureRequest: Codable, Sendable { public var requestId: String; public var wantImage: Bool?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", wantImage = "want_image" }
}
/// Brain -> shell: one drive-mode action. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct DriveAction: Codable, Sendable { public var requestId: String; public var action: String; public var displayId: UInt32?
    public var x: Double?; public var y: Double?; public var axId: Int?; public var text: String?; public var combo: String?
    public var dx: Double?; public var dy: Double?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", action, displayId = "display_id", x, y, axId = "ax_id", text, combo, dx, dy }
}
/// Brain -> shell: drive mode on/off (arms the kill switch). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct DriveSessionMsg: Codable, Sendable { public var active: Bool; public var jobId: String?
    enum CodingKeys: String, CodingKey { case active, jobId = "job_id" }
}
/// Brain -> shell: agent job card update. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct JobUpdate: Codable, Sendable { public var jobId: String; public var title: String; public var state: String; public var steps: [String]; public var result: String?
    enum CodingKeys: String, CodingKey { case jobId = "job_id", title, state, steps, result }
}
/// Brain -> shell: URL of the Home page. Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct HomeURL: Codable, Sendable { public var url: String }
/// Brain -> shell: a spoken line outside a turn (caption). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct SpeakMsg: Codable, Sendable { public var text: String }
/// Brain -> shell: shell-side settings (hotkeys, captions, debug dot). Brain -> shell. Decoded by BrainMessage.decode; handled in App/TurnController.swift.
public struct SettingsUpdate: Codable, Sendable { public var values: [String: JSONValue] }

/// One thing Clack gets ready at start: a model (downloaded if missing, then loaded) or the warm-up.
/// `state` is waiting, downloading, loading, ready or failed. Sent inside models.progress.
public struct ModelStep: Codable, Sendable, Equatable, Identifiable {
    public var id: String; public var label: String; public var detail: String; public var state: String
    public var doneBytes: Int?; public var totalBytes: Int?
    enum CodingKeys: String, CodingKey { case id, label, detail, state, doneBytes = "done_bytes", totalBytes = "total_bytes" }

    /// Calls: nothing. Needs: nothing.
    public init(id: String, label: String, detail: String = "", state: String = "waiting", doneBytes: Int? = nil, totalBytes: Int? = nil) {
        self.id = id; self.label = label; self.detail = detail; self.state = state; self.doneBytes = doneBytes; self.totalBytes = totalBytes
    }

    /// How much of a download has landed, 0...1, or nil when the size is unknown or it is not downloading.
    /// Calls: nothing. Needs: nothing.
    public var fraction: Double? {
        guard state == "downloading", let done = doneBytes, let total = totalBytes, total > 0 else { return nil }
        return min(1, max(0, Double(done) / Double(total)))
    }
}

/// Brain -> shell: model download/load progress while Clack gets ready (first window). Brain -> shell.
/// Decoded by BrainMessage.decode; handled in App/TurnController.swift (StartupStatus).
public struct ModelsProgress: Codable, Sendable, Equatable {
    public var steps: [ModelStep]; public var ready: Bool; public var summary: String; public var error: String?

    /// Calls: nothing. Needs: nothing.
    public init(steps: [ModelStep] = [], ready: Bool = false, summary: String = "", error: String? = nil) {
        self.steps = steps; self.ready = ready; self.summary = summary; self.error = error
    }
}

/// Every brain -> shell message, one case per wire type (unknown types are kept, not fatal).
public enum BrainMessage: Sendable {
    case helloAck(HelloAck), status(StatusMsg), sttPartial(SttText), sttFinal(SttText)
    case assistantSentence(AssistantSentence), sentenceStart(SentenceStart), speechDone(TurnRef)
    case overlayPoint(OverlayPoint), overlayDraw(OverlayDraw), overlayClear(TurnRef), cardShow(CardShow)
    case sceneShow(SceneShow), sceneFocus(SceneFocus), diagramShow(DiagramShow), diagramFocus(DiagramFocus)
    case insertText(InsertText), error(ErrorMsg)
    case permissionRequest(PermissionRequest), permissionDismiss(RequestRef), captureRequest(CaptureRequest)
    case driveAction(DriveAction), driveSession(DriveSessionMsg), jobUpdate(JobUpdate), homeURL(HomeURL), speak(SpeakMsg)
    case settingsUpdate(SettingsUpdate), modelsProgress(ModelsProgress)
    case unknown(String)

    /// Wire types the shell understands. Calls: nothing. Needs: nothing.
    public static let knownTypes: Set<String> = [
        "hello.ack", "status", "stt.partial", "stt.final", "assistant.sentence", "speech.sentence_start", "speech.done",
        "overlay.point", "overlay.draw", "overlay.clear", "card.show", "scene.show", "scene.focus", "diagram.show",
        "diagram.focus", "insert.text", "error",
        "permission.request", "permission.dismiss", "capture.request", "drive.action", "drive.session", "job.update",
        "home.url", "speak", "settings.update", "models.progress",
    ]

    /// Decode a JSON frame by its `type` field into the matching case.
    /// Calls: JSONDecoder. Needs: frames from Bridge/BrainClient.swift.
    public static func decode(_ data: Data) throws -> BrainMessage {
        /// Reads just the `type` field. Calls: nothing. Needs: nothing.
        struct T: Decodable { var type: String }
        let t = try JSONDecoder().decode(T.self, from: data).type
        let d = JSONDecoder()
        /// Decode the frame as X. Calls: JSONDecoder. Needs: nothing.
        func dec<X: Decodable>(_: X.Type) throws -> X { try d.decode(X.self, from: data) }
        switch t {
        case "hello.ack": return .helloAck(try dec(HelloAck.self))
        case "status": return .status(try dec(StatusMsg.self))
        case "stt.partial": return .sttPartial(try dec(SttText.self))
        case "stt.final": return .sttFinal(try dec(SttText.self))
        case "assistant.sentence": return .assistantSentence(try dec(AssistantSentence.self))
        case "speech.sentence_start": return .sentenceStart(try dec(SentenceStart.self))
        case "speech.done": return .speechDone(try dec(TurnRef.self))
        case "overlay.point": return .overlayPoint(try dec(OverlayPoint.self))
        case "overlay.draw": return .overlayDraw(try dec(OverlayDraw.self))
        case "overlay.clear": return .overlayClear(try dec(TurnRef.self))
        case "card.show": return .cardShow(try dec(CardShow.self))
        case "scene.show": return .sceneShow(try dec(SceneShow.self))
        case "scene.focus": return .sceneFocus(try dec(SceneFocus.self))
        case "diagram.show": return .diagramShow(try dec(DiagramShow.self))
        case "diagram.focus": return .diagramFocus(try dec(DiagramFocus.self))
        case "insert.text": return .insertText(try dec(InsertText.self))
        case "error": return .error(try dec(ErrorMsg.self))
        case "permission.request": return .permissionRequest(try dec(PermissionRequest.self))
        case "permission.dismiss": return .permissionDismiss(try dec(RequestRef.self))
        case "capture.request": return .captureRequest(try dec(CaptureRequest.self))
        case "drive.action": return .driveAction(try dec(DriveAction.self))
        case "drive.session": return .driveSession(try dec(DriveSessionMsg.self))
        case "job.update": return .jobUpdate(try dec(JobUpdate.self))
        case "home.url": return .homeURL(try dec(HomeURL.self))
        case "speak": return .speak(try dec(SpeakMsg.self))
        case "settings.update": return .settingsUpdate(try dec(SettingsUpdate.self))
        case "models.progress": return .modelsProgress(try dec(ModelsProgress.self))
        default: return .unknown(t)
        }
    }
}
