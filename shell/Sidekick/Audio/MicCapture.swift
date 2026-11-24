import AVFoundation
import Foundation

/// Microphone capture: 16 kHz mono PCM16 in 20 ms frames (640 bytes), with a
/// 300 ms pre-roll ring buffer (BUILD.md 6.1, 7.1).
///
/// `arm()` starts the engine (called when the first chord modifier goes down)
/// and keeps the last 300 ms. `startStreaming()` flushes the pre-roll and then
/// delivers every frame. `disarm()` stops the engine after a short grace period.
final class MicCapture {
    var onFrame: ((Data) -> Void)?
    var onLevel: ((Float) -> Void)?

    private let engine = AVAudioEngine()
    private var converter: AVAudioConverter?
    private let outFormat = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!
    private let queue = DispatchQueue(label: "sidekick.mic")
    private var pending = Data()
    private var preroll: [Data] = []
    private let prerollFrames = 15  // 300 ms
    private var streaming = false
    private(set) var running = false
    private var disarmWork: DispatchWorkItem?
    static let frameBytes = 640

    func arm() {
        disarmWork?.cancel()
        guard !running else { return }
        let input = engine.inputNode
        let inFormat = input.outputFormat(forBus: 0)
        guard inFormat.sampleRate > 0 else { return }
        converter = AVAudioConverter(from: inFormat, to: outFormat)
        input.removeTap(onBus: 0)
        input.installTap(onBus: 0, bufferSize: 1024, format: inFormat) { [weak self] buf, _ in
            self?.process(buf)
        }
        do {
            try engine.start()
            running = true
        } catch {
            NSLog("Sidekick: mic start failed: \(error)")
        }
    }

    func startStreaming() {
        arm()
        queue.async {
            for f in self.preroll { self.onFrame?(f) }
            self.preroll.removeAll()
            self.streaming = true
        }
    }

    func stopStreaming() {
        queue.async { self.streaming = false; self.pending.removeAll() }
    }

    /// Stop the engine after `grace` seconds unless re-armed.
    func disarm(grace: TimeInterval = 2.0) {
        disarmWork?.cancel()
        let w = DispatchWorkItem { [weak self] in
            guard let self, !self.streaming else { return }
            self.engine.inputNode.removeTap(onBus: 0)
            self.engine.stop()
            self.running = false
            self.queue.async { self.preroll.removeAll() }
        }
        disarmWork = w
        DispatchQueue.main.asyncAfter(deadline: .now() + grace, execute: w)
    }

    private func process(_ buf: AVAudioPCMBuffer) {
        guard let converter else { return }
        let ratio = outFormat.sampleRate / buf.format.sampleRate
        let cap = AVAudioFrameCount(Double(buf.frameLength) * ratio + 64)
        guard let out = AVAudioPCMBuffer(pcmFormat: outFormat, frameCapacity: cap) else { return }
        var fed = false
        var err: NSError?
        converter.convert(to: out, error: &err) { _, status in
            if fed { status.pointee = .noDataNow; return nil }
            fed = true
            status.pointee = .haveData
            return buf
        }
        guard err == nil, out.frameLength > 0, let ch = out.int16ChannelData else { return }
        let n = Int(out.frameLength)
        let data = Data(bytes: ch[0], count: n * 2)
        // level for the buddy meter
        var sum: Float = 0
        for i in 0..<n { let v = Float(ch[0][i]) / 32768; sum += v * v }
        let rms = sqrt(sum / Float(max(n, 1)))
        DispatchQueue.main.async { self.onLevel?(rms) }
        queue.async {
            self.pending.append(data)
            while self.pending.count >= Self.frameBytes {
                let frame = self.pending.prefix(Self.frameBytes)
                self.pending.removeFirst(Self.frameBytes)
                if self.streaming {
                    self.onFrame?(Data(frame))
                } else {
                    self.preroll.append(Data(frame))
                    if self.preroll.count > self.prerollFrames { self.preroll.removeFirst() }
                }
            }
        }
    }
}
