// JSONValue.swift (SidekickCore): an enum that holds any JSON value inside Codable messages.
//
// Calls: Foundation (Codable, JSONEncoder).
// Needs: nothing else.
// Used by: Core/Messages.swift (scene specs, settings values), Overlay/OverlayManager.swift
//     (passes scenes to the 3D web view), App code reading settings.update.

import Foundation

/// Arbitrary JSON (scene specs, settings values) carried through Codable messages.
public enum JSONValue: Codable, Equatable, Sendable {
    case null
    case bool(Bool)
    case number(Double)
    case string(String)
    case array([JSONValue])
    case object([String: JSONValue])

    /// Decode whichever JSON type is present. Calls: Decoder.singleValueContainer. Needs: nothing.
    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null; return }
        if let b = try? c.decode(Bool.self) { self = .bool(b); return }
        if let n = try? c.decode(Double.self) { self = .number(n); return }
        if let s = try? c.decode(String.self) { self = .string(s); return }
        if let a = try? c.decode([JSONValue].self) { self = .array(a); return }
        if let o = try? c.decode([String: JSONValue].self) { self = .object(o); return }
        throw DecodingError.dataCorruptedError(in: c, debugDescription: "unsupported JSON value")
    }

    /// Encode back to the same JSON type. Calls: Encoder.singleValueContainer. Needs: nothing.
    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .null: try c.encodeNil()
        case .bool(let b): try c.encode(b)
        case .number(let n): try c.encode(n)
        case .string(let s): try c.encode(s)
        case .array(let a): try c.encode(a)
        case .object(let o): try c.encode(o)
        }
    }

    /// Object member by key (nil for non-objects). Calls: nothing. Needs: nothing.
    public subscript(key: String) -> JSONValue? {
        if case .object(let o) = self { return o[key] }
        return nil
    }

    /// Typed accessors: string, number, bool, array (nil when the type differs). Calls: nothing. Needs: nothing.
    public var stringValue: String? { if case .string(let s) = self { return s }; return nil }
    public var doubleValue: Double? { if case .number(let n) = self { return n }; return nil }
    public var boolValue: Bool? { if case .bool(let b) = self { return b }; return nil }
    public var arrayValue: [JSONValue]? { if case .array(let a) = self { return a }; return nil }

    /// Serialized JSON text (for handing to a WKWebView).
    /// Calls: JSONEncoder. Needs: nothing.
    public func jsonString() -> String {
        guard let d = try? JSONEncoder().encode(self) else { return "null" }
        return String(decoding: d, as: UTF8.self)
    }

    /// Convert Foundation values (from JSONSerialization) into JSONValue. Calls: itself recursively. Needs: nothing.
    public static func from(_ any: Any?) -> JSONValue {
        switch any {
        case nil: return .null
        case let b as Bool: return .bool(b)
        case let i as Int: return .number(Double(i))
        case let d as Double: return .number(d)
        case let s as String: return .string(s)
        case let a as [Any]: return .array(a.map { from($0) })
        case let o as [String: Any]: return .object(o.mapValues { from($0) })
        default: return .null
        }
    }
}
