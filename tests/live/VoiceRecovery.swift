import Foundation

/// A confirmed command must arrive on a renewed ASR connection without reopening the input.
@main @MainActor
struct VoiceRecovery {
    static func main() async throws {
        guard let tts = RealtimeSocket(model: "qwen3-tts-flash-realtime") else { throw SpeechError.protocolError }
        let phrase = AsyncStream<String> { $0.yield("打开QQ音乐"); $0.finish() }
        var pcm = Data()
        try await tts.synthesize(phrase) { pcm.append($0) }
        tts.close()
        guard !pcm.isEmpty else { throw SpeechError.audio }
        let utterance = pcm + Data(count: 112_000)
        let controller = SpeechController()
        let events = AsyncThrowingStream<String, Error>.makeStream()
        let deadline = Task {
            try await Task.sleep(for: .seconds(28))
            events.continuation.finish(throwing: DiveError("Recovery timed out"))
        }
        var sender: Task<Void, Never>?
        var opened = 0
        var streams = Set<String>()
        var finals = 0
        defer {
            deadline.cancel()
            sender?.cancel()
            controller.stop()
            FlowLog.flush()
        }
        controller.onError = { events.continuation.finish(throwing: DiveError($0)) }
        controller.onUnconfirmed = { _ in events.continuation.finish(throwing: DiveError("Missing final")) }
        controller.onFinal = { text in
            if let stream = controller.streamID { streams.insert(stream) }
            events.continuation.yield(text)
        }
        controller.start(silenceMS: 5000) {
            opened += 1
            let packets = AsyncStream.makeStream(of: Data.self, bufferingPolicy: .bufferingNewest(25))
            sender = Task {
                for _ in 0..<2 {
                    for offset in stride(from: 0, to: utterance.count, by: 3200) {
                        if Task.isCancelled { return }
                        packets.continuation.yield(utterance.subdata(in: offset..<min(utterance.count, offset + 3200)))
                        // Pace the quiet tail slowly to exercise the local timeout before cloud VAD closes it.
                        let interval = offset < pcm.count ? 100 : 200
                        try? await Task.sleep(for: .milliseconds(interval))
                    }
                }
            }
            return packets.stream
        }
        for try await text in events.stream {
            guard text.contains("音乐") else { throw DiveError("Unexpected final") }
            finals += 1
            if finals == 2 { break }
        }
        guard opened == 1, streams.count == 2 else { throw DiveError("Expected renewed ASR on one input") }
        print("PASS ·", finals, "confirmed commands, two ASR connections, one continuous input")
    }
}
