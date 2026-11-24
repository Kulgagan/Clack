import Foundation

// Codable mirror of brain/sidekick_brain/protocol.py (the source of truth).
// Every message type has a fixture in protocol/fixtures/ decoded by SidekickTests.
// Geometry on the wire: display-local points, top-left origin, plus display_id.

// MARK: - Shared

public struct DisplayInfo: Codable, Equatable, Sendable {
    public var id: UInt32
    public var frameGlobal: [Double]
    public var scale: Double
    enum CodingKeys: String, CodingKey { case id, frameGlobal = "frame_global", scale }
    public init(id: UInt32, frameGlobal: [Double], scale: Double) { self.id = id; self.frameGlobal = frameGlobal; self.scale = scale }
}

public struct PermissionsInfo: Codable, Equatable, Sendable {
    public var screen = false, mic = false, ax = false
    public var inputMonitoring = false
    enum CodingKeys: String, CodingKey { case screen, mic, ax, inputMonitoring = "input_monitoring" }
    public init(screen: Bool = false, mic: Bool = false, ax: Bool = false, inputMonitoring: Bool = false) {
        self.screen = screen; self.mic = mic; self.ax = ax; self.inputMonitoring = inputMonitoring
    }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        screen = try c.decodeIfPresent(Bool.self, forKey: .screen) ?? false
        mic = try c.decodeIfPresent(Bool.self, forKey: .mic) ?? false
        ax = try c.decodeIfPresent(Bool.self, forKey: .ax) ?? false
        inputMonitoring = try c.decodeIfPresent(Bool.self, forKey: .inputMonitoring) ?? false
    }
}

public struct FrontApp: Codable, Equatable, Sendable {
    public var bundleId: String
    public var name: String
    public var pid: Int32
    enum CodingKeys: String, CodingKey { case bundleId = "bundle_id", name, pid }
    public init(bundleId: String = "", name: String = "", pid: Int32 = 0) { self.bundleId = bundleId; self.name = name; self.pid = pid }
}

public struct TurnDisplay: Codable, Equatable, Sendable {
    public var id: UInt32
    public var sizePt: [Double]
    public var scale: Double
    enum CodingKeys: String, CodingKey { case id, sizePt = "size_pt", scale }
    public init(id: UInt32, sizePt: [Double], scale: Double) { self.id = id; self.sizePt = sizePt; self.scale = scale }
}

public struct FocusedElementInfo: Codable, Equatable, Sendable {
    public var role: String
    public var isSecure: Bool
    public var appBundleId: String
    public var caretRectPt: [Double]?
    enum CodingKeys: String, CodingKey { case role, isSecure = "is_secure", appBundleId = "app_bundle_id", caretRectPt = "caret_rect_pt" }
    public init(role: String = "", isSecure: Bool = false, appBundleId: String = "", caretRectPt: [Double]? = nil) {
        self.role = role; self.isSecure = isSecure; self.appBundleId = appBundleId; self.caretRectPt = caretRectPt
    }
}

public struct ScreenImage: Codable, Equatable, Sendable {
    public var jpegB64: String
    public var wPx: Int
    public var hPx: Int
    enum CodingKeys: String, CodingKey { case jpegB64 = "jpeg_b64", wPx = "w_px", hPx = "h_px" }
    public init(jpegB64: String, wPx: Int, hPx: Int) { self.jpegB64 = jpegB64; self.wPx = wPx; self.hPx = hPx }
}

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
    public init(id: Int, role: String, subrole: String = "", title: String = "", description: String = "",
                value: String = "", help: String = "", frame: [Double], enabled: Bool = true) {
        self.id = id; self.role = role; self.subrole = subrole; self.title = title; self.description = description
        self.value = value; self.help = help; self.frame = frame; self.enabled = enabled
    }
}

public struct Shape: Codable, Equatable, Sendable {
    public var kind: String
    public var x: Double?, y: Double?, x1: Double?, y1: Double?, x2: Double?, y2: Double?
    public var n: Int?
}

public struct Anchor: Codable, Equatable, Sendable {
    public var displayId: UInt32
    public var x: Double
    public var y: Double
    enum CodingKeys: String, CodingKey { case displayId = "display_id", x, y }
}

// MARK: - Shell -> Brain

public protocol ShellMessage: Encodable { static var type: String { get } }

private enum TypeKey: String, CodingKey { case type }

/// Encodes a message with its `type` field first.
public func encodeShellMessage<M: ShellMessage>(_ m: M) throws -> Data {
    let body = try JSONEncoder().encode(m)
    guard var obj = try JSONSerialization.jsonObject(with: body) as? [String: Any] else { return body }
    obj["type"] = M.type
    return try JSONSerialization.data(withJSONObject: obj)
}

public struct Hello: ShellMessage, Codable { public static let type = "hello"
    public var shellVersion: String; public var displays: [DisplayInfo]; public var permissions: PermissionsInfo
    enum CodingKeys: String, CodingKey { case shellVersion = "shell_version", displays, permissions }
    public init(shellVersion: String, displays: [DisplayInfo], permissions: PermissionsInfo) {
        self.shellVersion = shellVersion; self.displays = displays; self.permissions = permissions
    }
}

public struct TurnBegin: ShellMessage, Codable { public static let type = "turn.begin"
    public var turnId: String; public var mode: String; public var frontmostApp: FrontApp; public var windowTitle: String
    public var display: TurnDisplay; public var focusedElement: FocusedElementInfo
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", mode, frontmostApp = "frontmost_app", windowTitle = "window_title", display, focusedElement = "focused_element" }
    public init(turnId: String, mode: String, frontmostApp: FrontApp, windowTitle: String, display: TurnDisplay, focusedElement: FocusedElementInfo) {
        self.turnId = turnId; self.mode = mode; self.frontmostApp = frontmostApp; self.windowTitle = windowTitle
        self.display = display; self.focusedElement = focusedElement
    }
}

public struct TurnScreenshot: ShellMessage, Codable { public static let type = "turn.screenshot"
    public var turnId: String; public var full: ScreenImage
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", full }
    public init(turnId: String, full: ScreenImage) { self.turnId = turnId; self.full = full }
}

public struct TurnAXSnapshot: ShellMessage, Codable { public static let type = "turn.ax_snapshot"
    public var turnId: String; public var elements: [AXElementInfo]
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", elements }
    public init(turnId: String, elements: [AXElementInfo]) { self.turnId = turnId; self.elements = elements }
}

public struct TurnStroke: ShellMessage, Codable { public static let type = "turn.stroke"
    public var turnId: String; public var points: [[Double]]; public var kind: String; public var bbox: [Double]
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", points, kind, bbox }
    public init(turnId: String, points: [[Double]], kind: String, bbox: [Double]) { self.turnId = turnId; self.points = points; self.kind = kind; self.bbox = bbox }
}

public struct TurnText: ShellMessage, Codable { public static let type = "turn.text"
    public var turnId: String; public var text: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text }
    public init(turnId: String, text: String) { self.turnId = turnId; self.text = text }
}

public struct TurnEnd: ShellMessage, Codable { public static let type = "turn.end"
    public var turnId: String; public var reason: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", reason }
    public init(turnId: String, reason: String) { self.turnId = turnId; self.reason = reason }
}

public struct PartClicked: ShellMessage, Codable { public static let type = "ui.part_clicked"
    public var turnId: String; public var sceneId: String; public var partId: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", sceneId = "scene_id", partId = "part_id" }
    public init(turnId: String, sceneId: String, partId: String) { self.turnId = turnId; self.sceneId = sceneId; self.partId = partId }
}

public struct SceneClosed: ShellMessage, Codable { public static let type = "ui.scene_closed"
    public var sceneId: String
    enum CodingKeys: String, CodingKey { case sceneId = "scene_id" }
    public init(sceneId: String) { self.sceneId = sceneId }
}

public struct CardClosed: ShellMessage, Codable { public static let type = "ui.card_closed"
    public var cardId: String
    enum CodingKeys: String, CodingKey { case cardId = "card_id" }
    public init(cardId: String) { self.cardId = cardId }
}

public struct Interrupt: ShellMessage, Codable { public static let type = "interrupt"
    public var reason: String
    public init(reason: String) { self.reason = reason }
}

public struct DictationInserted: ShellMessage, Codable { public static let type = "dictation.inserted"
    public var turnId: String; public var text: String; public var method: String; public var elementRef: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text, method, elementRef = "element_ref" }
    public init(turnId: String, text: String, method: String, elementRef: String) { self.turnId = turnId; self.text = text; self.method = method; self.elementRef = elementRef }
}

public struct DictationEditObserved: ShellMessage, Codable { public static let type = "dictation.edit_observed"
    public var turnId: String; public var inserted: String; public var now: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", inserted, now }
    public init(turnId: String, inserted: String, now: String) { self.turnId = turnId; self.inserted = inserted; self.now = now }
}

public struct InsertResult: ShellMessage, Codable { public static let type = "insert.result"
    public var turnId: String; public var ok: Bool; public var method: String; public var error: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", ok, method, error }
    public init(turnId: String, ok: Bool, method: String, error: String? = nil) { self.turnId = turnId; self.ok = ok; self.method = method; self.error = error }
}

public struct SettingsChanged: ShellMessage, Codable { public static let type = "settings.changed"
    public var key: String; public var value: JSONValue
    public init(key: String, value: JSONValue) { self.key = key; self.value = value }
}

public struct PermissionResponse: ShellMessage, Codable { public static let type = "permission.response"
    public var requestId: String; public var decision: String
    enum CodingKeys: String, CodingKey { case requestId = "request_id", decision }
    public init(requestId: String, decision: String) { self.requestId = requestId; self.decision = decision }
}

public struct CaptureResult: ShellMessage, Codable { public static let type = "capture.result"
    public var requestId: String; public var display: TurnDisplay?; public var full: ScreenImage?
    public var elements: [AXElementInfo]; public var frontmostApp: FrontApp; public var windowTitle: String; public var error: String?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", display, full, elements, frontmostApp = "frontmost_app", windowTitle = "window_title", error }
    public init(requestId: String, display: TurnDisplay?, full: ScreenImage?, elements: [AXElementInfo], frontmostApp: FrontApp, windowTitle: String, error: String? = nil) {
        self.requestId = requestId; self.display = display; self.full = full; self.elements = elements
        self.frontmostApp = frontmostApp; self.windowTitle = windowTitle; self.error = error
    }
}

public struct DriveResult: ShellMessage, Codable { public static let type = "drive.result"
    public var requestId: String; public var ok: Bool; public var method: String; public var error: String?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", ok, method, error }
    public init(requestId: String, ok: Bool, method: String, error: String? = nil) { self.requestId = requestId; self.ok = ok; self.method = method; self.error = error }
}

public struct DriveKilled: ShellMessage, Codable { public static let type = "drive.killed"
    public var reason: String
    public init(reason: String) { self.reason = reason }
}

public struct JobControl: ShellMessage, Codable { public static let type = "job.control"
    public var jobId: String; public var action: String; public var text: String
    enum CodingKeys: String, CodingKey { case jobId = "job_id", action, text }
    public init(jobId: String, action: String, text: String = "") { self.jobId = jobId; self.action = action; self.text = text }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        jobId = try c.decode(String.self, forKey: .jobId); action = try c.decode(String.self, forKey: .action)
        text = try c.decodeIfPresent(String.self, forKey: .text) ?? ""
    }
}

public let shellMessageTypes: [String: Decodable.Type] = [
    Hello.type: Hello.self, TurnBegin.type: TurnBegin.self, TurnScreenshot.type: TurnScreenshot.self,
    TurnAXSnapshot.type: TurnAXSnapshot.self, TurnStroke.type: TurnStroke.self, TurnText.type: TurnText.self,
    TurnEnd.type: TurnEnd.self, PartClicked.type: PartClicked.self, SceneClosed.type: SceneClosed.self,
    CardClosed.type: CardClosed.self, Interrupt.type: Interrupt.self, DictationInserted.type: DictationInserted.self,
    DictationEditObserved.type: DictationEditObserved.self, InsertResult.type: InsertResult.self,
    SettingsChanged.type: SettingsChanged.self, PermissionResponse.type: PermissionResponse.self,
    CaptureResult.type: CaptureResult.self, DriveResult.type: DriveResult.self, DriveKilled.type: DriveKilled.self,
    JobControl.type: JobControl.self,
]

// MARK: - Brain -> Shell

public struct HelloAck: Codable, Sendable { public var brainVersion: String; public var profile: String; public var modelsLoaded: [String]; public var engine: String
    enum CodingKeys: String, CodingKey { case brainVersion = "brain_version", profile, modelsLoaded = "models_loaded", engine }
}
public struct StatusMsg: Codable, Sendable { public var state: String; public var detail: String? }
public struct SttText: Codable, Sendable { public var turnId: String; public var text: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text }
}
public struct AssistantSentence: Codable, Sendable { public var turnId: String; public var idx: Int; public var text: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, text }
}
public struct SentenceStart: Codable, Sendable { public var turnId: String; public var idx: Int
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx }
}
public struct TurnRef: Codable, Sendable { public var turnId: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id" }
}
public struct OverlayPoint: Codable, Sendable { public var turnId: String; public var idx: Int; public var displayId: UInt32
    public var x: Double; public var y: Double; public var label: String; public var snapped: Bool
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, displayId = "display_id", x, y, label, snapped }
}
public struct OverlayDraw: Codable, Sendable { public var turnId: String; public var idx: Int; public var displayId: UInt32
    public var shape: Shape; public var label: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, displayId = "display_id", shape, label }
}
public struct CardShow: Codable, Sendable { public var turnId: String; public var idx: Int; public var cardId: String
    public var title: String; public var body: String; public var anchor: Anchor?; public var kind: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, cardId = "card_id", title, body, anchor, kind }
}
public struct SceneShow: Codable, Sendable { public var sceneId: String; public var scene: JSONValue
    enum CodingKeys: String, CodingKey { case sceneId = "scene_id", scene }
}
public struct SceneFocus: Codable, Sendable { public var sceneId: String; public var partId: String
    enum CodingKeys: String, CodingKey { case sceneId = "scene_id", partId = "part_id" }
}
public struct InsertText: Codable, Sendable { public var turnId: String; public var text: String; public var purpose: String; public var allowNewlines: Bool?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text, purpose, allowNewlines = "allow_newlines" }
}
public struct ErrorMsg: Codable, Sendable { public var code: String; public var message: String; public var turnId: String?
    enum CodingKeys: String, CodingKey { case code, message, turnId = "turn_id" }
}
public struct PermissionRequest: Codable, Sendable { public var requestId: String; public var title: String; public var detail: String; public var allowAlways: Bool
    enum CodingKeys: String, CodingKey { case requestId = "request_id", title, detail, allowAlways = "allow_always" }
}
public struct RequestRef: Codable, Sendable { public var requestId: String
    enum CodingKeys: String, CodingKey { case requestId = "request_id" }
}
public struct CaptureRequest: Codable, Sendable { public var requestId: String; public var wantImage: Bool?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", wantImage = "want_image" }
}
public struct DriveAction: Codable, Sendable { public var requestId: String; public var action: String; public var displayId: UInt32?
    public var x: Double?; public var y: Double?; public var axId: Int?; public var text: String?; public var combo: String?
    public var dx: Double?; public var dy: Double?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", action, displayId = "display_id", x, y, axId = "ax_id", text, combo, dx, dy }
}
public struct DriveSessionMsg: Codable, Sendable { public var active: Bool; public var jobId: String?
    enum CodingKeys: String, CodingKey { case active, jobId = "job_id" }
}
public struct JobUpdate: Codable, Sendable { public var jobId: String; public var title: String; public var state: String; public var steps: [String]; public var result: String?
    enum CodingKeys: String, CodingKey { case jobId = "job_id", title, state, steps, result }
}
public struct HomeURL: Codable, Sendable { public var url: String }
public struct SpeakMsg: Codable, Sendable { public var text: String }
public struct SettingsUpdate: Codable, Sendable { public var values: [String: JSONValue] }

public enum BrainMessage: Sendable {
    case helloAck(HelloAck), status(StatusMsg), sttPartial(SttText), sttFinal(SttText)
    case assistantSentence(AssistantSentence), sentenceStart(SentenceStart), speechDone(TurnRef)
    case overlayPoint(OverlayPoint), overlayDraw(OverlayDraw), overlayClear(TurnRef), cardShow(CardShow)
    case sceneShow(SceneShow), sceneFocus(SceneFocus), insertText(InsertText), error(ErrorMsg)
    case permissionRequest(PermissionRequest), permissionDismiss(RequestRef), captureRequest(CaptureRequest)
    case driveAction(DriveAction), driveSession(DriveSessionMsg), jobUpdate(JobUpdate), homeURL(HomeURL), speak(SpeakMsg)
    case settingsUpdate(SettingsUpdate)
    case unknown(String)

    public static let knownTypes: Set<String> = [
        "hello.ack", "status", "stt.partial", "stt.final", "assistant.sentence", "speech.sentence_start", "speech.done",
        "overlay.point", "overlay.draw", "overlay.clear", "card.show", "scene.show", "scene.focus", "insert.text", "error",
        "permission.request", "permission.dismiss", "capture.request", "drive.action", "drive.session", "job.update",
        "home.url", "speak", "settings.update",
    ]

    public static func decode(_ data: Data) throws -> BrainMessage {
        struct T: Decodable { var type: String }
        let t = try JSONDecoder().decode(T.self, from: data).type
        let d = JSONDecoder()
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
        default: return .unknown(t)
        }
    }
}
