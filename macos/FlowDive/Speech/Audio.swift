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

/// Voice processing needs microphone and speaker on the same engine to cancel acoustic echo.
final class SpeechAudio {
    private var engine: AVAudioEngine?
    private var node: AVAudioPlayerNode?
    private struct Packet {
        let buffer: AVAudioPCMBuffer
        let played: @MainActor () -> Void
    }
    private var pending: [Packet] = []
    private let format = AVAudioFormat(standardFormatWithSampleRate: 16000, channels: 1)!
    private var finishInput: (() -> Void)?

    // A fresh output-only graph never touches inputNode, even after a previous mic session.
    private func startEngine(_ next: AVAudioEngine) throws {
        let player = AVAudioPlayerNode()
        next.attach(player)
        next.connect(player, to: next.mainMixerNode, format: format)
        let playing = node?.isPlaying == true
        if playing { node?.pause() }
        do {
            try next.start()
        } catch {
            if playing { node?.play() }
            throw error
        }
        node?.stop()
        engine?.stop()
        engine = next
        node = player
        for packet in pending { schedule(packet, on: player) }
        if playing { player.play() }
    }

    func start() throws -> AsyncStream<Data> { try capture { $0 } }

    func startLocal() throws -> AsyncStream<MicrophoneBlock> {
        try capture(requireContinuous: true) { MicrophoneBlock(bytes: $0, endMS: UInt64(Date().timeIntervalSince1970 * 1000)) }
    }

    private func capture<T: Sendable>(requireContinuous: Bool = false,
                                      _ transform: @escaping (Data) -> T) throws -> AsyncStream<T> {
        let engine = AVAudioEngine()
        let input = engine.inputNode
        let device = input.inputFormat(forBus: 0)
        guard device.sampleRate > 0, device.channelCount > 0 else { throw SpeechError.audio }
        try input.setVoiceProcessingEnabled(true)
        let source = input.outputFormat(forBus: 0)
        let converter = try MicrophonePCM(source: source)
        let (stream, output) = AsyncStream<T>.makeStream(bufferingPolicy: .bufferingNewest(25))
        input.installTap(onBus: 0, bufferSize: 2048, format: source) { buffer, _ in
            do {
                let bytes = try converter.convert(buffer)
                if !bytes.isEmpty, case .dropped = output.yield(transform(bytes)), requireContinuous { output.finish() }
            } catch {
                FlowLog.error("audio.conversion", ["code": (error as NSError).code])
                output.finish()
            }
        }
        do {
            try startEngine(engine)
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

    func stopRecording() throws {
        guard let finishInput else { return }
        finishInput()
        self.finishInput = nil
        if pending.isEmpty { stop() }
        else { try startEngine(AVAudioEngine()) }
    }

    func stop() {
        finishInput?()
        finishInput = nil
        guard let engine else { return }
        silence()
        engine.stop()
        self.engine = nil
        node = nil
        FlowLog.info("audio.stop")
    }

    func enqueue(_ bytes: Data, played: @escaping @MainActor () -> Void) throws {
        let count = bytes.count / 2
        guard count > 0, bytes.count.isMultiple(of: 2),
              let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count)),
              let samples = buffer.floatChannelData else { throw SpeechError.audio }
        buffer.frameLength = AVAudioFrameCount(count)
        bytes.withUnsafeBytes { raw in
            for index in 0..<count {
                samples[0][index] = Float(raw.loadUnaligned(fromByteOffset: index * 2, as: Int16.self)) / 32768
            }
        }
        if engine == nil { try startEngine(AVAudioEngine()) }
        guard let node, engine?.isRunning == true else { throw SpeechError.audio }
        let packet = Packet(buffer: buffer, played: played)
        pending.append(packet)
        schedule(packet, on: node)
    }

    private func schedule(_ packet: Packet, on player: AVAudioPlayerNode) {
        player.scheduleBuffer(packet.buffer, completionCallbackType: .dataPlayedBack) { [weak self, weak player] _ in
            Task { @MainActor in
                // Stopping or replacing a player also fires its outstanding completions.
                guard let self, let player, self.node === player,
                      let index = self.pending.firstIndex(where: { $0.buffer === packet.buffer }) else { return }
                self.pending.remove(at: index).played()
            }
        }
    }

    func play() {
        if let node, engine?.isRunning == true && !node.isPlaying { node.play() }
    }

    func pause() {
        node?.pause()
    }

    func silence() {
        pending.removeAll()
        node?.stop()
    }
}
