import AVFoundation

/// Opt-in, time-limited diagnostic in the signed app. No session, screen or action executor.
@MainActor
enum EchoTest {
    static func run(_ mode: String) async {
        guard AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else {
            print("FlowDive microphone access is not authorized")
            exit(2)
        }
        if mode == "check" {
            print("FlowDive microphone authorized")
            exit(0)
        }
        guard ["baseline", "quiet", "speak", "inject", "resume", "vad"].contains(mode) else { exit(2) }
        do {
            let passed = try await mode == "vad" ? VADProbe.run() : measure(mode)
            FlowLog.flush()
            exit(passed ? 0 : 1)
        } catch {
            FlowLog.flush()
            print("Echo test failed", String(describing: type(of: error)), (error as NSError).code)
            exit(2)
        }
    }

    static func synthesize(_ text: String) async throws -> Data {
        guard let tts = RealtimeSocket(model: "qwen3-tts-flash-realtime") else { throw SpeechError.protocolError }
        defer { tts.close() }
        let sentence = AsyncStream<String> { $0.yield(text); $0.finish() }
        var pcm = Data()
        try await tts.synthesize(sentence) { pcm.append($0) }
        // Remove variable TTS padding so inserted gaps have a known length.
        return try pcm.withUnsafeBytes { raw in
            let samples = raw.bindMemory(to: Int16.self)
            guard let first = samples.firstIndex(where: { abs(Int($0)) > 100 }),
                  let last = samples.lastIndex(where: { abs(Int($0)) > 100 }) else { throw SpeechError.audio }
            return pcm.subdata(in: (first * 2)..<((last + 1) * 2))
        }
    }

    private static func measure(_ mode: String) async throws -> Bool {
        let audio = SpeechAudio()
        let speech = SpeechController(audio: audio)
        var feeder: Task<Void, Never>?
        defer {
            feeder?.cancel()
            speech.stop()
        }
        var ready: ContinuousClock.Instant?
        var started = false, interrupted = false, matched = false, failed = false
        let line = mode == "quiet" ? "这是一段回声测试。现在播报完毕。" : "一，二，三，四，五，六，七，八。"
        var begins = 0, finals = 0, overlap = false, beforePlayback = 0
        var pausedID: String?
        var echo: PlaybackEcho?
        var resumed = false
        speech.onError = { _ in failed = true }
        speech.onPlaybackError = { _ in failed = true }
        speech.onUnconfirmed = { [weak speech] _ in
            speech?.silence(reason: "unconfirmed")
            if !started && mode != "baseline" { ready = .now }
            else { failed = true }
        }
        speech.onBegan = { [weak speech] in
            // Keep the diagnostic prompt out of an utterance already in progress.
            if !started && mode != "baseline" {
                ready = nil
                beforePlayback += 1
                return
            }
            begins += 1
            guard let speech else { return }
            speech.setPlaybackPaused(true)
            echo = speech.echoReference
            if speech.playback.paused && speech.playback.played > 0 {
                interrupted = true
                pausedID = speech.playbackID
                // Exercise a second sentence arriving while the first is paused.
                if mode == "resume" { speech.speak("现在播报完毕。", final: true, turn: "echo-test") }
            }
        }
        speech.onFinal = { [weak speech] text in
            if !started && mode != "baseline" { ready = .now; return }
            finals += 1
            guard let speech else { return }
            let matchedEcho = echo?.matches(text) == true
            overlap = overlap || matchedEcho
            if VoiceInput.command.accepts(text) && !matchedEcho {
                speech.silence()
            } else if let pausedID, pausedID == speech.playbackID, speech.playback.paused {
                speech.setPlaybackPaused(false)
                resumed = !speech.playback.paused && speech.playbackID == pausedID
            }
            let words = text.filter { $0.isLetter }
            matched = matched || words == "蓝色天空"
        }
        speech.onInput = { _ in
            if ready == nil && beforePlayback == 0 { ready = .now }
        }

        if mode == "inject" || mode == "resume" {
            // Only the synthesized utterance and silence are sent to ASR.
            let pcm = try await synthesize(mode == "resume" ? "嗯。" : "蓝色天空")
            speech.start { [weak speech] in
                _ = try audio.start()
                let (packets, sink) = AsyncStream<Data>.makeStream()
                feeder = Task {
                    var offset = 0
                    let silence = Data(count: 640)
                    while !Task.isCancelled {
                        if let speech, speech.playback.played >= 9600, offset < pcm.count {
                            if offset == 0 { FlowLog.info("test.inject") }
                            let next = min(pcm.count, offset + 640)
                            sink.yield(pcm.subdata(in: offset..<next))
                            offset = next
                        } else {
                            sink.yield(silence)
                        }
                        try? await Task.sleep(for: .milliseconds(20))
                    }
                }
                return packets
            }
        } else {
            speech.startBailian()
        }

        let deadline = ContinuousClock.now.advanced(by: .seconds(12))
        var tail: ContinuousClock.Instant?
        var observed = false
        while !failed, ContinuousClock.now < deadline {
            if mode == "baseline" {
                if let ready, FlowLog.elapsed(ready) >= 5000 {
                    observed = true
                    break
                }
            } else if !started, let ready, FlowLog.elapsed(ready) >= 1200 {
                started = true
                speech.speak(line, final: mode != "resume", turn: "echo-test")
            }
            if started, tail == nil, speech.playback.complete || (finals > 0 && speech.playbackID == nil) {
                tail = .now
            }
            if let tail, FlowLog.elapsed(tail) >= 1200 {
                observed = true
                break
            }
            try await Task.sleep(for: .milliseconds(25))
        }
        let progress = speech.playback
        let ok: Bool
        switch mode {
        case "baseline": ok = begins == 0
        case "quiet": ok = progress.complete && begins == 0
        case "resume": ok = interrupted && resumed && begins == 1 && finals == 1 && progress.complete
        default: ok = interrupted && !progress.complete && begins == 1 && finals == 1 && matched
        }
        let passed = observed && !failed && ok && speech.playbackID == nil
        print(passed ? "PASS" : "FAIL", mode, "preroll", beforePlayback,
              "begins", begins, "finals", finals, "matched", matched,
              "overlap", overlap, "played_ms", progress.played / 32, "complete", progress.complete, "interrupted", interrupted, "resumed", resumed)
        return passed
    }
}
