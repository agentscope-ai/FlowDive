import AVFoundation

/// One converter per tap keeps the resampler continuous across buffers.
final class MicrophonePCM {
    private let converter: AVAudioConverter
    private var channel = 0
    private var primaryActive = false

    init(source: AVAudioFormat) throws {
        guard source.sampleRate > 0, source.channelCount > 0,
              let target = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: false),
              let converter = AVAudioConverter(from: source, to: target)
        else { throw SpeechError.audio }
        self.converter = converter
        // Discrete channel layouts can produce silent mono output without an explicit map.
        if source.channelCount > 1 { converter.channelMap = [0] }
    }

    private func selectChannel(_ buffer: AVAudioPCMBuffer) {
        guard !primaryActive, buffer.format.channelCount > 1, let samples = buffer.floatChannelData else { return }
        let stride = buffer.stride
        func audible(_ index: Int) -> Bool {
            let data = samples[index]
            return (0..<Int(buffer.frameLength)).contains { abs(data[$0 * stride]) >= 1.0 / 32768 }
        }
        // Once the processed mic is active, never switch to an echo channel during a pause.
        primaryActive = audible(0)
        let next: Int
        if primaryActive { next = 0 }
        else if channel == 0, let fallback = (1..<Int(buffer.format.channelCount)).first(where: audible) {
            next = fallback
        } else { return }
        guard next != channel else { return }
        converter.channelMap = [NSNumber(value: next)]
        FlowLog.debug("audio.channel", ["from": channel, "to": next])
        channel = next
    }

    func convert(_ buffer: AVAudioPCMBuffer) throws -> Data {
        guard buffer.frameLength > 0 else { return Data() }
        selectChannel(buffer)
        let target = converter.outputFormat
        let capacity = AVAudioFrameCount(ceil(Double(buffer.frameLength) * target.sampleRate / buffer.format.sampleRate)) + 32
        guard let pcm = AVAudioPCMBuffer(pcmFormat: target, frameCapacity: capacity) else { throw SpeechError.audio }
        var supplied = false
        var error: NSError?
        let status = converter.convert(to: pcm, error: &error) { _, state in
            if supplied {
                state.pointee = .noDataNow
                return nil
            }
            supplied = true
            state.pointee = .haveData
            return buffer
        }
        if let error { throw error }
        guard status != .error, let samples = pcm.int16ChannelData else { throw SpeechError.audio }
        return Data(bytes: samples[0], count: Int(pcm.frameLength) * 2)
    }
}

final class SpeechAudio {
    private var engine: AVAudioEngine?
    private var finishInput: (() -> Void)?

    func start() throws -> AsyncStream<MicrophoneBlock> {
        let engine = AVAudioEngine()
        let input = engine.inputNode
        let device = input.inputFormat(forBus: 0)
        guard device.sampleRate > 0, device.channelCount > 0 else { throw SpeechError.audio }
        try input.setVoiceProcessingEnabled(true)
        let source = input.outputFormat(forBus: 0)
        let converter = try MicrophonePCM(source: source)
        let (stream, output) = AsyncStream<MicrophoneBlock>.makeStream(bufferingPolicy: .bufferingNewest(25))
        input.installTap(onBus: 0, bufferSize: 2048, format: source) { buffer, _ in
            do {
                let bytes = try converter.convert(buffer)
                guard !bytes.isEmpty else { return }
                let block = MicrophoneBlock(bytes: bytes, endMS: UInt64(Date().timeIntervalSince1970 * 1000))
                if case .dropped = output.yield(block) { output.finish() }
            } catch {
                FlowLog.error("audio.conversion", ["code": (error as NSError).code])
                output.finish()
            }
        }
        do {
            try engine.start()
            self.engine = engine
        } catch {
            input.removeTap(onBus: 0)
            output.finish()
            throw error
        }
        finishInput = {
            input.removeTap(onBus: 0)
            output.finish()
        }
        FlowLog.info("audio.start", ["channels": Int(source.channelCount), "sample_rate": source.sampleRate,
                                     "device_channels": Int(device.channelCount), "device_sample_rate": device.sampleRate,
                                     "voice_processing": input.isVoiceProcessingEnabled, "muted": input.isVoiceProcessingInputMuted])
        return stream
    }

    func stop() {
        guard let engine else { return }
        finishInput?()
        finishInput = nil
        engine.stop()
        self.engine = nil
        FlowLog.info("audio.stop")
    }
}
