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
    /// A name for a control that has none (Core/ScreenParts.swift), the part of the window it is in (1 is the first of
    /// ActionResult.areas) and the row it belongs to; nil when there is none.
    public var hint: String?; public var area: Int?; public var row: Int?
    /// Calls: nothing. Needs: nothing.
    public init(id: Int, role: String, subrole: String = "", title: String = "", description: String = "",
                value: String = "", help: String = "", frame: [Double], enabled: Bool = true) {
        self.id = id; self.role = role; self.subrole = subrole; self.title = title; self.description = description
        self.value = value; self.help = help; self.frame = frame; self.enabled = enabled
    }
}

/// A part of the front window (dialog, menu, popover, main, sidebar, toolbar, footer). Sent inside action.result.
public struct ScreenArea: Codable, Equatable, Sendable {
    public var kind: String; public var name: String; public var frame: [Double]
    /// Calls: nothing. Needs: nothing.
    public init(kind: String, name: String = "", frame: [Double]) { self.kind = kind; self.name = name; self.frame = frame }
}

/// Shared: a drawing shape in overlay.draw (an arrow to x, y; a circle, highlight or underline of x1, y1, x2, y2).
public struct Shape: Codable, Equatable, Sendable {
    public var kind: String
    public var x: Double?, y: Double?, x1: Double?, y1: Double?, x2: Double?, y2: Double?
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

/// Shell -> brain: change a setting.
public struct SettingsChanged: ShellMessage, Codable { public static let type = "settings.changed"
    public var key: String; public var value: JSONValue
    /// Calls: nothing. Needs: nothing.
    public init(key: String, value: JSONValue) { self.key = key; self.value = value }
}

/// Shell -> brain: answer to a permission prompt (once / always = for this task / deny).
public struct PermissionResponse: ShellMessage, Codable { public static let type = "permission.response"
    public var requestId: String; public var decision: String
    enum CodingKeys: String, CodingKey { case requestId = "request_id", decision }
    /// Calls: nothing. Needs: nothing.
    public init(requestId: String, decision: String) { self.requestId = requestId; self.decision = decision }
}

/// Shell -> brain: outcome of a drive.action (from Control/DriveSession.swift).
public struct DriveResult: ShellMessage, Codable { public static let type = "drive.result"
    public var requestId: String; public var ok: Bool; public var method: String; public var error: String?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", ok, method, error }
    /// Calls: nothing. Needs: nothing.
    public init(requestId: String, ok: Bool, method: String, error: String? = nil) { self.requestId = requestId; self.ok = ok; self.method = method; self.error = error }
}

/// Shell -> brain: something happened to the Mac (sleep, wake, away, back, audio_output, memory_low). From App/SystemWatcher.swift.
public struct SystemEvent: ShellMessage, Codable, Sendable { public static let type = "system.event"
    public var kind: String
    /// Calls: nothing. Needs: nothing.
    public init(kind: String) { self.kind = kind }
}

/// How to take a direct action back: another direct.request. Sent inside direct.result.
public struct DirectUndo: Codable, Equatable, Sendable {
    public var op: String; public var args: [String: JSONValue]
    /// Calls: nothing. Needs: nothing.
    public init(_ op: String, _ args: [String: JSONValue]) { self.op = op; self.args = args }
}

/// Shell -> brain: the outcome of a direct.request. `data` is what was read back afterwards, never what was asked for.
public struct DirectResult: ShellMessage, Codable, Sendable { public static let type = "direct.result"
    public var requestId: String; public var ok: Bool; public var error: String?
    public var data: [String: JSONValue]; public var choices: [String]; public var undo: DirectUndo?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", ok, error, data, choices, undo }
    /// Calls: nothing. Needs: nothing.
    public init(requestId: String, ok: Bool, error: String? = nil, data: [String: JSONValue] = [:], choices: [String] = [], undo: DirectUndo? = nil) {
        self.requestId = requestId; self.ok = ok; self.error = error; self.data = data; self.choices = choices; self.undo = undo
    }
}

/// Shell -> brain: the user took over (Esc, mouse moved, talk chord).
public struct DriveKilled: ShellMessage, Codable { public static let type = "drive.killed"
    public var reason: String
    /// Calls: nothing. Needs: nothing.
    public init(reason: String) { self.reason = reason }
}

/// Shared: one calendar event or reminder read with EventKit (Control/QuickActions.swift). Times are local
/// "YYYY-MM-DDTHH:MM", empty when there is none. Sent inside action.result.
public struct DataItem: Codable, Equatable, Sendable {
    public var title: String; public var start: String; public var end: String
    public var allDay: Bool; public var source: String; public var location: String
    enum CodingKeys: String, CodingKey { case title, start, end, allDay = "all_day", source, location }
    /// Calls: nothing. Needs: nothing.
    public init(title: String, start: String = "", end: String = "", allDay: Bool = false, source: String = "", location: String = "") {
        self.title = title; self.start = start; self.end = end; self.allDay = allDay; self.source = source; self.location = location
    }
    /// Missing keys take their defaults. Calls: Decoder. Needs: nothing.
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        title = try c.decode(String.self, forKey: .title)
        start = try c.decodeIfPresent(String.self, forKey: .start) ?? ""
        end = try c.decodeIfPresent(String.self, forKey: .end) ?? ""
        allDay = try c.decodeIfPresent(Bool.self, forKey: .allDay) ?? false
        source = try c.decodeIfPresent(String.self, forKey: .source) ?? ""
        location = try c.decodeIfPresent(String.self, forKey: .location) ?? ""
    }

    /// A date as the wire wants it: local time, "YYYY-MM-DDTHH:MM". Calls: DateFormatter. Needs: nothing.
    public static func wireTime(_ date: Date, timeZone: TimeZone = .current) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = timeZone
        f.dateFormat = "yyyy-MM-dd'T'HH:mm"
        return f.string(from: date)
    }

    /// Parse a wire time ("YYYY-MM-DDTHH:MM", or a bare "YYYY-MM-DD" as midnight) in local time.
    /// Calls: DateFormatter. Needs: nothing; nil for anything else.
    public static func parseWireTime(_ s: String, timeZone: TimeZone = .current) -> Date? {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = timeZone
        for fmt in ["yyyy-MM-dd'T'HH:mm", "yyyy-MM-dd'T'HH:mm:ss", "yyyy-MM-dd"] {
            f.dateFormat = fmt
            if let d = f.date(from: s) { return d }
        }
        return nil
    }
}

/// Shared: the element that would receive typing now (inside action.result). `secure`: a password field.
public struct FocusInfo: Codable, Equatable, Sendable {
    public var role: String; public var secure: Bool; public var frame: [Double]?; public var value: String
    /// Calls: nothing. Needs: nothing.
    public init(role: String, secure: Bool = false, frame: [Double]? = nil, value: String = "") {
        self.role = role; self.secure = secure; self.frame = frame; self.value = value
    }
}

/// Shell -> brain: reply to action.request (calendar or reminder items, or what is on screen after
/// opening an app: AX elements and OCR text, no image). From Control/QuickActions.swift.
public struct ActionResult: ShellMessage, Codable, Sendable { public static let type = "action.result"
    public var requestId: String; public var ok: Bool; public var items: [DataItem]; public var app: FrontApp
    public var windowTitle: String; public var elements: [AXElementInfo]; public var screenText: [ScreenTextItem]
    public var error: String?
    /// The front window [x, y, w, h] in display points, its app's menu commands ("File > New Window (cmd+n)"),
    /// the field that would get typing, and how long the look took.
    public var windowFrame: [Double]?; public var menus: [String]?; public var focused: FocusInfo?; public var readMs: Int?
    /// The display all of this is on (the front window's).
    public var displayId: UInt32?
    /// A small picture of the front window, and what it covers in display points, when the brain asked to see it.
    public var image: ScreenImage?; public var imageFrame: [Double]?
    /// Where the picture changed since the last look (boxes in display points): what the list of things cannot show.
    public var moved: [[Double]]?
    /// Named things further down the window, out of sight ("AXButton Send"): reached by scrolling.
    public var below: [String]?
    /// How the action asked about (ActionRequest.after) went (Core/Reaction.swift), how long that took, and what reacted.
    public var outcome: ReactionOutcome?; public var waitedMs: Int?; public var signs: [String]?
    /// Why `elements` is not all there is ("count", "time", "depth", "no answer"); nil when it is.
    public var cut: String?
    /// The parts of the window (AXElementInfo.area).
    public var areas: [ScreenArea]?
    enum CodingKeys: String, CodingKey {
        case requestId = "request_id", ok, items, app, windowTitle = "window_title", elements, screenText = "screen_text", error
        case windowFrame = "window_frame", menus, focused, readMs = "read_ms", displayId = "display_id", image, imageFrame = "image_frame", moved, below
        case outcome, waitedMs = "waited_ms", signs, cut, areas
    }
    /// Calls: nothing. Needs: nothing.
    public init(requestId: String, ok: Bool = true, items: [DataItem] = [], app: FrontApp = FrontApp(), windowTitle: String = "",
                elements: [AXElementInfo] = [], screenText: [ScreenTextItem] = [], error: String? = nil) {
        self.requestId = requestId; self.ok = ok; self.items = items; self.app = app; self.windowTitle = windowTitle
        self.elements = elements; self.screenText = screenText; self.error = error
    }
    /// A failed request. Calls: nothing. Needs: nothing.
    public static func failed(_ requestId: String, _ error: String) -> ActionResult {
        ActionResult(requestId: requestId, ok: false, error: error)
    }
}

/// Wire type -> struct for every shell message (used by the fixture tests). Calls: nothing. Needs: nothing.
public let shellMessageTypes: [String: Decodable.Type] = [
    Hello.type: Hello.self, TurnBegin.type: TurnBegin.self, TurnScreenshot.type: TurnScreenshot.self,
    TurnAXSnapshot.type: TurnAXSnapshot.self, TurnScreenText.type: TurnScreenText.self,
    TurnStroke.type: TurnStroke.self, TurnText.type: TurnText.self,
    TurnEnd.type: TurnEnd.self, PartClicked.type: PartClicked.self, SceneClosed.type: SceneClosed.self,
    CardClosed.type: CardClosed.self, Interrupt.type: Interrupt.self,
    DictationEditObserved.type: DictationEditObserved.self, InsertResult.type: InsertResult.self,
    SettingsChanged.type: SettingsChanged.self, PermissionResponse.type: PermissionResponse.self,
    DriveResult.type: DriveResult.self, DriveKilled.type: DriveKilled.self,
    ActionResult.type: ActionResult.self, DirectResult.type: DirectResult.self, SystemEvent.type: SystemEvent.self,
]

// MARK: - Brain -> Shell
// Each is decoded by BrainMessage.decode (below) and handled in App/TurnController.swift.

/// Brain -> shell: reply to hello (version, profile, loaded models, engine).
public struct HelloAck: Codable, Sendable { public var brainVersion: String; public var profile: String; public var modelsLoaded: [String]; public var engine: String
    enum CodingKeys: String, CodingKey { case brainVersion = "brain_version", profile, modelsLoaded = "models_loaded", engine }
}
/// Brain -> shell: state for the menu bar and buddy (idle, listening, thinking, speaking, loading, error).
public struct StatusMsg: Codable, Sendable { public var state: String; public var detail: String? }
/// Brain -> shell: partial or final transcript (stt.partial / stt.final).
public struct SttText: Codable, Sendable { public var turnId: String; public var text: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text }
}
/// Brain -> shell: caption text of sentence idx.
public struct AssistantSentence: Codable, Sendable { public var turnId: String; public var idx: Int; public var text: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, text }
}
/// Brain -> shell: sentence idx started playing (releases its overlays).
public struct SentenceStart: Codable, Sendable { public var turnId: String; public var idx: Int
    /// When each word of the caption starts (ms after this message) and the audio's length; nil without a voice.
    public var wordMs: [Int]?; public var durationMs: Int?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, wordMs = "word_ms", durationMs = "duration_ms" }
}
/// Brain -> shell: a turn reference (speech.done, overlay.clear).
public struct TurnRef: Codable, Sendable { public var turnId: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id" }
}
/// Brain -> shell: fly the buddy to a point when sentence idx starts.
public struct OverlayPoint: Codable, Sendable { public var turnId: String; public var idx: Int; public var displayId: UInt32
    public var x: Double; public var y: Double; public var label: String; public var snapped: Bool
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, displayId = "display_id", x, y, label, snapped }
}
/// Brain -> shell: draw a shape when sentence idx starts.
public struct OverlayDraw: Codable, Sendable { public var turnId: String; public var idx: Int; public var displayId: UInt32
    public var shape: Shape; public var label: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, displayId = "display_id", shape, label }
}
/// Brain -> shell: show a card.
public struct CardShow: Codable, Sendable { public var turnId: String; public var idx: Int; public var cardId: String
    public var title: String; public var body: String; public var anchor: Anchor?; public var kind: String?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, cardId = "card_id", title, body, anchor, kind }
}
/// Brain -> shell: open the 3D panel with a scene.
public struct SceneShow: Codable, Sendable { public var sceneId: String; public var scene: JSONValue
    enum CodingKeys: String, CodingKey { case sceneId = "scene_id", scene }
}
/// Brain -> shell: highlight a part in the 3D panel.
public struct SceneFocus: Codable, Sendable { public var sceneId: String; public var partId: String
    enum CodingKeys: String, CodingKey { case sceneId = "scene_id", partId = "part_id" }
}
/// Brain -> shell: open the diagram panel with a laid-out flowchart when sentence idx starts ([DIAGRAM]).
/// The whole frame is kept as `payload` for diagram.html, which draws the boxes and routes the brain placed
/// (brain/clack_brain/diagram/layout.py).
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
/// ([FOCUS]).
public struct DiagramFocus: Codable, Sendable { public var turnId: String; public var idx: Int; public var diagramId: String; public var nodeId: String
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", idx, diagramId = "diagram_id", nodeId = "node_id" }
}
/// Brain -> shell: insert text into the focused field (dictation or draft).
public struct InsertText: Codable, Sendable { public var turnId: String; public var text: String; public var purpose: String; public var allowNewlines: Bool?
    enum CodingKeys: String, CodingKey { case turnId = "turn_id", text, purpose, allowNewlines = "allow_newlines" }
}
/// Brain -> shell: an error to show.
public struct ErrorMsg: Codable, Sendable { public var code: String; public var message: String; public var turnId: String?
    enum CodingKeys: String, CodingKey { case code, message, turnId = "turn_id" }
}
/// Brain -> shell: ask before something that cannot be undone (brain/clack_brain/guard.py).
public struct PermissionRequest: Codable, Sendable { public var requestId: String; public var title: String; public var detail: String; public var allowAlways: Bool
    enum CodingKeys: String, CodingKey { case requestId = "request_id", title, detail, allowAlways = "allow_always" }
}
/// Brain -> shell: a request reference (permission.dismiss).
public struct RequestRef: Codable, Sendable { public var requestId: String
    enum CodingKeys: String, CodingKey { case requestId = "request_id" }
}
/// Brain -> shell: one thing to do on the Mac (Control/DriveSession.swift). `role` and `label` are what the brain
/// saw at (x, y): the shell checks them again before it clicks. `pid`: the app that must be in front.
public struct DriveAction: Codable, Sendable { public var requestId: String; public var action: String; public var displayId: UInt32?
    public var x: Double?; public var y: Double?; public var axId: Int?; public var role: String?; public var label: String?
    public var toX: Double?; public var toY: Double?; public var toAxId: Int?; public var toRole: String?; public var toLabel: String?
    public var text: String?; public var combo: String?; public var path: String?
    public var dx: Double?; public var dy: Double?; public var pid: Int32?
    /// The target's state as the brain saw it ("on", "off"): another one by now means nothing is done ("changed"),
    /// unless `force` (the brain has looked again).
    public var was: String?; public var force: Bool?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", action, displayId = "display_id", x, y, axId = "ax_id", role, label
        case toX = "to_x", toY = "to_y", toAxId = "to_ax_id", toRole = "to_role", toLabel = "to_label", text, combo, path, dx, dy, pid, was, force }
}
/// Brain -> shell: a quick action inside a talk turn (brain/clack_brain/actions.py): open an app or website,
/// read the calendar or reminders (Control/QuickActions.swift), or read the front window's controls for a reply
/// that clicks through it ("controls", App/TurnController.swift). Answered with action.result.
public struct ActionRequest: Codable, Sendable {
    public var requestId: String; public var kind: String; public var target: String?
    public var start: String?; public var end: String?; public var view: String?; public var day: String?
    public var displayId: UInt32?; public var withText: Bool?
    /// open: the browser to open a website in. Looks at the screen: wait this long for it to settle; menus too.
    public var withApp: String?; public var settleMs: Int?; public var withMenus: Bool?; public var withImage: Bool?
    /// The drive.action whose effect to wait for, and what that should be: toggled, chosen, focused, text (expectText in
    /// the focused field), menu, page. See brain/clack_brain/protocol.py.
    public var after: String?; public var expect: String?; public var expectText: String?
    enum CodingKeys: String, CodingKey {
        case requestId = "request_id", kind, target, start, end, view, day, displayId = "display_id", withText = "with_text"
        case withApp = "with_app", settleMs = "settle_ms", withMenus = "with_menus", withImage = "with_image"
        case after, expect, expectText = "expect_text"
    }
    /// Calls: nothing. Needs: nothing.
    public init(requestId: String, kind: String, target: String? = nil, start: String? = nil, end: String? = nil,
                view: String? = nil, day: String? = nil, displayId: UInt32? = nil, withText: Bool? = nil) {
        self.requestId = requestId; self.kind = kind; self.target = target; self.start = start; self.end = end
        self.view = view; self.day = day; self.displayId = displayId; self.withText = withText
    }
}
/// Brain -> shell: one everyday thing macOS can do itself (brain/clack_brain/direct.py, Control/DirectActions.swift). dry: only find
/// what it is about. Answered with direct.result.
public struct DirectRequest: Codable, Sendable { public var requestId: String; public var op: String; public var args: [String: JSONValue]; public var dry: Bool?
    enum CodingKeys: String, CodingKey { case requestId = "request_id", op, args, dry }
}
/// Brain -> shell: drive mode on/off (arms the kill switch).
public struct DriveSessionMsg: Codable, Sendable { public var active: Bool; public var jobId: String?
    enum CodingKeys: String, CodingKey { case active, jobId = "job_id" }
}
/// Brain -> shell: URL of the Home page.
public struct HomeURL: Codable, Sendable { public var url: String }
/// Brain -> shell: a spoken line outside a turn (caption).
public struct SpeakMsg: Codable, Sendable { public var text: String }
/// Brain -> shell: shell-side settings (hotkeys, captions, debug dot).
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
/// Shown by App/StartupCard.swift.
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
    case permissionRequest(PermissionRequest), permissionDismiss(RequestRef)
    case driveAction(DriveAction), driveSession(DriveSessionMsg), homeURL(HomeURL), speak(SpeakMsg)
    case settingsUpdate(SettingsUpdate), modelsProgress(ModelsProgress), actionRequest(ActionRequest)
    case directRequest(DirectRequest)
    case unknown(String)

    /// Wire types the shell understands. Calls: nothing. Needs: nothing.
    public static let knownTypes: Set<String> = [
        "hello.ack", "status", "stt.partial", "stt.final", "assistant.sentence", "speech.sentence_start", "speech.done",
        "overlay.point", "overlay.draw", "overlay.clear", "card.show", "scene.show", "scene.focus", "diagram.show",
        "diagram.focus", "insert.text", "error",
        "permission.request", "permission.dismiss", "drive.action", "drive.session",
        "home.url", "speak", "settings.update", "models.progress", "action.request", "direct.request",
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
        case "drive.action": return .driveAction(try dec(DriveAction.self))
        case "drive.session": return .driveSession(try dec(DriveSessionMsg.self))
        case "home.url": return .homeURL(try dec(HomeURL.self))
        case "speak": return .speak(try dec(SpeakMsg.self))
        case "settings.update": return .settingsUpdate(try dec(SettingsUpdate.self))
        case "models.progress": return .modelsProgress(try dec(ModelsProgress.self))
        case "action.request": return .actionRequest(try dec(ActionRequest.self))
        case "direct.request": return .directRequest(try dec(DirectRequest.self))
        default: return .unknown(t)
        }
    }
}
