// ScreenText.swift: read the text on a screenshot with the Vision framework (on-device OCR).
//
// Calls: Vision (VNRecognizeTextRequest, VNImageRequestHandler).
// Needs: the turn's CGImage from ScreenCapture.capture and its display size in points.
// Used by: App/TurnController.swift (turn.screen_text after each turn screenshot). The brain snaps
//     points to these lines (brain/clack_brain/turn.py on_screen_text), which is what lets the buddy
//     land on the words of a diagram, chart, PDF or image that has no Accessibility elements.

import CoreGraphics
import ClackCore
import Vision

/// On-device text recognition for turn screenshots.
/// Calls: Vision. Needs: nothing else.
enum ScreenText {
    /// Every line of text in the image, with frames in display points (top-left origin).
    /// Accurate mode takes about 0.3 s for a full Retina screen, so call it off the main thread;
    /// the screenshot has already been sent by then, so this never delays the reply.
    /// Calls: VNImageRequestHandler.perform. Needs: the display size the image covers, in points.
    static func recognize(_ image: CGImage, displayWidth: Double, displayHeight: Double) -> [ScreenTextItem] {
        let req = VNRecognizeTextRequest()
        req.recognitionLevel = .accurate
        req.usesLanguageCorrection = false  // screen text is names and code, not prose to correct
        do {
            try VNImageRequestHandler(cgImage: image).perform([req])
        } catch {
            return []
        }
        return (req.results ?? []).compactMap { obs in
            guard let text = obs.topCandidates(1).first?.string, !text.isEmpty else { return nil }
            let b = obs.boundingBox  // normalized, bottom-left origin
            return ScreenTextItem(text: text, frame: [b.minX * displayWidth, (1 - b.maxY) * displayHeight,
                                                      b.width * displayWidth, b.height * displayHeight])
        }
    }
}
