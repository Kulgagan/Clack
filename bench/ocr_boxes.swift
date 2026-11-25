// ocr_boxes.swift: print the text the Vision framework finds in an image, with boxes, as JSON.
//
// Calls: Vision (VNRecognizeTextRequest), ImageIO.
// Needs: macOS 13+.
// Used by: bench/diagram_pointing_eval.py (--ocr), to measure snapping points to on-screen text.
//
// Usage: swift bench/ocr_boxes.swift image.png [fast|accurate]
// Output: {"ms": 123, "w": 3024, "h": 1964, "items": [{"text": "...", "box": [x, y, w, h]}, ...]}
//         boxes in image pixels, top-left origin.

import Foundation
import ImageIO
import Vision

let args = CommandLine.arguments
guard args.count >= 2, let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: args[1]) as CFURL, nil),
      let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
    FileHandle.standardError.write("usage: ocr_boxes.swift image.png [fast|accurate]\n".data(using: .utf8)!)
    exit(1)
}
let w = Double(img.width), h = Double(img.height)
let req = VNRecognizeTextRequest()
req.recognitionLevel = args.count > 2 && args[2] == "fast" ? .fast : .accurate
req.usesLanguageCorrection = false
let t0 = Date()
try VNImageRequestHandler(cgImage: img).perform([req])
let ms = Date().timeIntervalSince(t0) * 1000
var items: [[String: Any]] = []
for obs in req.results ?? [] {
    guard let cand = obs.topCandidates(1).first else { continue }
    let b = obs.boundingBox  // normalized, bottom-left origin
    items.append(["text": cand.string,
                  "box": [b.minX * w, (1 - b.maxY) * h, b.width * w, b.height * h]])
}
let out: [String: Any] = ["ms": Int(ms), "w": w, "h": h, "items": items]
print(String(data: try JSONSerialization.data(withJSONObject: out), encoding: .utf8)!)
