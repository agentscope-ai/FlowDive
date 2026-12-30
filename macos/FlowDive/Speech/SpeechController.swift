import AVFoundation
import Foundation

/// Both the producer and the player must finish. A gap between sentences is not the end.
struct PlaybackProgress {
    var queued = 0
    var played = 0
    var synthesized = false
    var paused = false
    var canPlay: Bool { !paused && played < queued }
    var complete: Bool { synthesized && queued > 0 && played == queued }
}

/// One microphone stream per listening period. Invalidate callbacks before cancelling I/O.
@MainActor
final class SpeechController {
    var onInput: ((Bool) -> Void)?
    var streamID: String? { local?.streamID ?? asr?.streamID }
    var onBusy: ((Bool) -> Void)?
    private(set) var busy = false {
        didSet { if busy != oldValue { onBusy?(busy) } }
    }
    var onBegan: (() -> Void)?
    var onPartial: ((String) -> Void)?
    var onFinal: ((String) -> Void)?
    var onDiscard: (() -> Void)?
    var onUnconfirmed: ((String) -> Void)?
    var onError: ((String) -> Void)?
    var onPlaybackError: ((String) -> Void)?

    private let audio: SpeechAudio
    private let localInput: () async throws -> AsyncStream<MicrophoneBlock>
    private(set) var playback = PlaybackProgress()
    private var rendered: PlaybackEcho?
    var echoReference: PlaybackEcho? {
        guard let rendered, rendered.isRecent else { return nil }
        return rendered
    }
    private var listening: Task<Void, Never>?
    private var speaking: Task<Void, Never>?
    private var phrases: AsyncStream<String>.Continuation?
    private var asr: RealtimeSocket?
    private var local: LocalSpeech?
    private var tts: RealtimeSocket?
    var playbackID: String? { tts?.streamID }

    init(audio: SpeechAudio = SpeechAudio(),
         localInput: (() async throws -> AsyncStream<MicrophoneBlock>)? = nil) {
        self.audio = audio
        self.localInput = localInput ?? {
            try await Self.requestMicrophone()
            return try audio.startLocal()
        }
    }

    private static func requestMicrophone() async throws {
        try Task.checkCancellation()
        let allowed = await AVCaptureDevice.requestAccess(for: .audio)
        FlowLog.info("audio.permission", ["allowed": allowed])
        guard allowed else { throw SpeechError.permission }
        try Task.checkCancellation()
    }

    func startLocal(_ transport: LocalSpeechTransport) {
        guard !busy else { return }
        stopListening()
        local = LocalSpeech(transport: transport)
        FlowLog.info("asr.start", ["stream": streamID, "kind": "local"])
    }

    func receive(_ event: ServerEvent) {
        guard let local, event.type == "asr", event.stream?.lowercased() == local.streamID else { return }
        switch event.state {
        case "ready":
            local.start(source: localInput, input: { [weak self] in self?.onInput?($0) },
                        failed: { [weak self, weak local] error in
                guard let self, let local, self.local === local else { return }
                recognitionFailed(error)
            })
        case "started": handle(.began)
        case "partial": handle(.partial(event.text ?? ""))
        case "final": handle(.final(event.text ?? ""))
        case "discarded":
            guard busy else { return }
            busy = false
            onDiscard?()
        case "unconfirmed": handle(.unconfirmed(event.text ?? ""))
        case "error": recognitionFailed(event.text ?? localized("本地语音识别不可用", "Local speech recognition unavailable"))
        default: break
        }
    }

    private func handle(_ event: SpeechEvent) {
        switch event {
        case .began:
            guard !busy else { return }
            busy = true
            onBegan?()
        case .partial(let text):
            if busy { onPartial?(text) }
        case .final(let text):
            guard busy else { return }
            busy = false
            onFinal?(text)
        case .unconfirmed(let text):
            guard busy else { return }
            busy = false
            onUnconfirmed?(text)
        }
    }

    private func recognitionFailed(_ message: String) {
        stopListening()
        onError?(message)
    }

    func startBailian() {
        start { [audio] in
            try await Self.requestMicrophone()
            return try audio.start()
        }
    }

    func start(silenceMS: Int = RealtimeSocket.defaultSilenceMS, source: @escaping () async throws -> AsyncStream<Data>) {
        guard !busy else { return }
        stopListening()
        guard let socket = RealtimeSocket(model: "qwen3-asr-flash-realtime") else {
            onError?(localized("请先设置 DASHSCOPE_API_KEY", "Set DASHSCOPE_API_KEY to use DashScope"))
            return
        }
        asr = socket
        FlowLog.info("asr.start", ["stream": socket.streamID])
        listening = Task { [self] in
            do {
                // Buffer the start of the utterance while the cloud connection opens.
                let packets = try await source()
                try Task.checkCancellation()
                while let current = asr {
                    try await current.listen(packets: { packets }, silenceMS: silenceMS, input: { [weak self] silent in
                        guard let self, asr === current else { return }
                        onInput?(silent)
                    }) { [weak self] event in
                        guard let self, asr === current else { return }
                        handle(event)
                    }
                    current.close()
                    try Task.checkCancellation()
                    guard asr === current else { return }
                    // A forced final ends the cloud session. Keep the same microphone tap.
                    asr = RealtimeSocket(model: "qwen3-asr-flash-realtime")
                    FlowLog.info("asr.renew", ["stream": asr?.streamID, "previous": current.streamID])
                }
            } catch {
                guard !Task.isCancelled, let current = asr else { return }
                current.failed(error)
                recognitionFailed((error as? SpeechError)?.message ?? "语音识别已断开，请重新开启麦克风")
            }
        }
    }

    /// A recognizer switch must preserve the current reply.
    func stopListening() {
        if let streamID { FlowLog.info("asr.stop", ["stream": streamID]) }
        listening?.cancel()
        listening = nil
        asr?.close()
        asr = nil
        local?.stop()
        local = nil
        busy = false
        guard tts != nil else { audio.stop(); return }
        do {
            try audio.stopRecording()
        } catch {
            audio.stop()
            silence(reason: "output_unavailable")
            onPlaybackError?(localized("无法切换音频输出", "Could not switch audio output"))
        }
    }

    func stop() {
        silence(reason: "shutdown")
        stopListening()
    }

    func speak(_ text: String, final: Bool, turn: String?) {
        if phrases == nil && !text.isEmpty { beginReply() }
        FlowLog.debug("tts.enqueue", ["stream": tts?.streamID, "turn": turn, "chars": text.count, "final": final])
        for sentence in RealtimeSocket.sentences(text) { phrases?.yield(sentence) }
        if final {
            phrases?.finish()
            phrases = nil
        }
    }

    private func beginReply() {
        silence(reason: "replaced")
        playback = PlaybackProgress()
        guard let socket = RealtimeSocket(model: "qwen3-tts-flash-realtime") else {
            onPlaybackError?(localized("请先设置 DASHSCOPE_API_KEY", "Set DASHSCOPE_API_KEY to read replies aloud"))
            return
        }
        let queue = AsyncStream.makeStream(of: String.self)
        phrases = queue.continuation
        tts = socket
        speaking = Task { [self] in
            defer { socket.close() }
            do {
                try Task.checkCancellation()
                var sentence = "", offset = 0
                try await socket.synthesize(queue.stream, onSentence: { text in
                    sentence = text
                    offset = playback.queued
                }) { [weak self] bytes in
                    guard let self, tts === socket else { throw CancellationError() }
                    // Bound the unconfirmed audio when pausing or changing devices.
                    var remaining = bytes
                    while !remaining.isEmpty {
                        let packet = remaining.prefix(playback.queued == 0 ? 640 : 3200)
                        try enqueue(packet, from: socket, sentence: sentence, offset: offset)
                        remaining = remaining.dropFirst(packet.count)
                    }
                }
                guard tts === socket else { return }
                guard playback.queued > 0 else { throw SpeechError.protocolError }
                playback.synthesized = true
                finishPlayback(socket)
            } catch {
                guard tts === socket else { return }
                socket.failed(error)
                silence(reason: "error")
                onPlaybackError?(localized("播报失败，回复已保留在浮条中", "Playback failed. The reply is still available as text."))
            }
        }
    }

    private func enqueue(_ bytes: Data, from socket: RealtimeSocket, sentence: String, offset: Int) throws {
        let count = bytes.count
        let queued = ContinuousClock.now
        try audio.enqueue(bytes) { [weak self] in
            // AVAudioPlayerNode also calls completion handlers when stop() clears the queue.
            guard let self, tts === socket else { return }
            if playback.played == 0 {
                FlowLog.info("tts.playback_start", ["stream": socket.streamID, "buffer_ms": count / 32,
                                                    "elapsed_ms": FlowLog.elapsed(queued)])
            }
            playback.played += count
            rendered = PlaybackEcho(sentence: sentence, playedMS: (playback.played - offset) / 32)
            finishPlayback(socket)
        }
        playback.queued += count
        // Incoming audio must not restart a paused reply.
        if playback.canPlay { audio.play() }
    }

    func setPlaybackPaused(_ paused: Bool) {
        guard let tts, playback.paused != paused else { return }
        playback.paused = paused
        if paused { audio.pause() }
        else if playback.canPlay { audio.play() }
        FlowLog.info(paused ? "tts.pause" : "tts.resume", [
            "stream": tts.streamID, "played_ms": playback.played / 32, "queued_ms": playback.queued / 32
        ])
    }

    private func finishPlayback(_ socket: RealtimeSocket) {
        guard playback.complete else { return }
        FlowLog.info("tts.playback_end", ["stream": socket.streamID, "played_ms": playback.played / 32])
        // A VAD start may arrive just after the last buffer finished.
        tts = nil
        playback.paused = false
        speaking = nil
        if streamID == nil { audio.stop() }
    }

    func silence(reason: String = "cancel") {
        let socket = tts
        tts = nil
        rendered = nil
        playback.paused = false
        phrases?.finish()
        phrases = nil
        speaking?.cancel()
        speaking = nil
        audio.silence()
        if streamID == nil { audio.stop() }
        if let socket {
            FlowLog.info("tts.stop", ["stream": socket.streamID, "kind": reason,
                                      "played_ms": playback.played / 32, "queued_ms": playback.queued / 32])
            socket.close()
        }
    }
}

enum SpeechError: Error {
    case permission, audio, stalled, protocolError
    var message: String {
        switch self {
        case .permission: "请在系统设置中允许 FlowDive 使用麦克风"
        case .audio: "音频设备不可用"
        case .stalled: localized("麦克风或上传已中断，请重新开启麦克风", "Audio input stopped. Turn the microphone back on.")
        case .protocolError: "百炼语音服务无响应或返回错误"
        }
    }
}

@MainActor
final class RealtimeSocket {
    let streamID = UUID().uuidString.lowercased()
    private let socket: URLSessionWebSocketTask
    private let model: String

    init?(model: String) {
        guard let key = ProcessInfo.processInfo.environment["DASHSCOPE_API_KEY"], !key.isEmpty,
              let url = URL(string: "wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model=\(model)")
        else { return nil }
        self.model = model
        var request = URLRequest(url: url, timeoutInterval: 20)
        request.setValue("Bearer \(key)", forHTTPHeaderField: "Authorization")
        socket = URLSession.shared.webSocketTask(with: request)
    }

    func failed(_ error: Error) {
        FlowLog.error("speech.failed", ["stream": streamID, "model": model,
                                        "error_type": String(describing: type(of: error)), "code": (error as NSError).code,
                                        "http": (socket.response as? HTTPURLResponse)?.statusCode, "close_code": socket.closeCode.rawValue])
    }

    func close() { socket.cancel(with: .goingAway, reason: nil) }

    func send(_ type: String, _ fields: [String: Any] = [:]) async throws {
        try Task.checkCancellation()
        var event = fields
        event["event_id"] = UUID().uuidString
        event["type"] = type
        let data = try JSONSerialization.data(withJSONObject: event)
        try await socket.send(.string(String(decoding: data, as: UTF8.self)))
    }

    func receive() async throws -> (String, [String: Any]) {
        let message = try await socket.receive()
        try Task.checkCancellation()
        let data: Data
        switch message {
        case .string(let text): data = Data(text.utf8)
        case .data(let bytes): data = bytes
        @unknown default: throw SpeechError.protocolError
        }
        guard let event = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              let type = event["type"] as? String else { throw SpeechError.protocolError }
        if type == "error" || type.hasSuffix(".failed") {
            let detail = event["error"] as? [String: Any]
            FlowLog.error("speech.service_error", ["stream": streamID, "kind": type, "code": detail?["code"] as? String])
            throw SpeechError.protocolError
        }
        return (type, event)
    }

    func configure(_ settings: [String: Any]) async throws {
        let started = ContinuousClock.now
        FlowLog.info("speech.connect", ["stream": streamID, "model": model])
        socket.resume()
        guard try await receive().0 == "session.created" else { throw SpeechError.protocolError }
        FlowLog.debug("speech.created", ["stream": streamID, "elapsed_ms": FlowLog.elapsed(started)])
        try await send("session.update", ["session": settings])
        let (kind, event) = try await receive()
        guard kind == "session.updated" else { throw SpeechError.protocolError }
        let session = event["session"] as? [String: Any]
        let vad = session?["turn_detection"] as? [String: Any]
        FlowLog.info("speech.ready", ["stream": streamID, "elapsed_ms": FlowLog.elapsed(started),
                                      "server_silence_ms": vad?["silence_duration_ms"],
                                      "server_threshold": vad?["threshold"]])
    }
}
