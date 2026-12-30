import Foundation

/// Replay the same synthesized PCM into both VAD settings. No audio devices or desktop agent.
@main @MainActor
struct VoiceVAD {
    static let bytesPerMS = VoiceFixture.bytesPerMS

    struct Sample {
        let name: String
        let pcm: Data
        let expected: [String]
    }

    static func samples() async throws -> [Sample] {
        let open = try await VoiceFixture.synthesize("打开QQ音乐")
        let pause = try await VoiceFixture.synthesize("暂停音乐")
        let volume = try await VoiceFixture.synthesize("提高音量")
        let verb = try await VoiceFixture.synthesize("请帮我打开")
        let target = try await VoiceFixture.synthesize("备忘录")
        var cases = [
            Sample(name: "open", pcm: open, expected: ["打开QQ音乐"]),
            Sample(name: "pause", pcm: pause, expected: ["暂停音乐"]),
            Sample(name: "volume", pcm: volume, expected: ["提高音量"]),
            Sample(name: "idle", pcm: Data(count: 3000 * bytesPerMS) + pause, expected: ["暂停音乐"])
        ]
        for gap in [250, 500, 600] {
            cases.append(Sample(name: "gap\(gap)", pcm: verb + Data(count: gap * bytesPerMS) + target,
                                expected: ["请帮我打开备忘录"]))
        }
        cases.append(Sample(name: "two", pcm: pause + Data(count: 1200 * bytesPerMS) + open,
                            expected: ["暂停音乐", "打开QQ音乐"]))
        return cases
    }

    static func recognize(_ sample: Sample, silenceMS: Int, round: Int) async throws {
        guard let asr = RealtimeSocket(model: "qwen3-asr-flash-realtime") else { throw SpeechError.protocolError }
        let queue = AsyncStream.makeStream(of: Data.self)
        let audio = Data(count: 200 * bytesPerMS) + sample.pcm
        var end: ContinuousClock.Instant?
        var sender: Task<Void, Never>?
        var finished = false
        var begins = 0, drafts = 0
        var finals: [String] = []
        var latency: Int?
        defer {
            sender?.cancel()
            queue.continuation.finish()
            asr.close()
        }
        do {
            try await asr.listen(packets: {
                sender = Task {
                    await VoiceFixture.replay(audio, to: queue.continuation, marker: audio.count - 1) { end = .now }
                    if Task.isCancelled { return }
                    finished = true
                    asr.close()
                }
                return queue.stream
            }, silenceMS: silenceMS) { event in
                switch event {
                case .began: begins += 1
                case .partial: break
                case .unconfirmed: drafts += 1
                case .final(let text):
                    finals.append(text)
                    latency = end.map { FlowLog.elapsed($0) }
                }
            }
        } catch {
            if !finished { throw error }
        }
        func normalize(_ text: String) -> String {
            text.lowercased().filter { $0.isLetter || $0.isNumber }
        }
        let exact = finals.map(normalize) == sample.expected.map(normalize)
        print(round, sample.name, silenceMS, asr.streamID, begins, finals.count, drafts,
              latency ?? -1, exact, finals.joined(separator: "|"), separator: "\t")
        fflush(stdout)
    }

    static func run() async throws {
        let cases = try await samples()
        print("round\tcase\tms\tstream\tstarts\tfinals\tdrafts\tlast_final_ms\texact\ttranscript")
        for round in 1...3 {
            for sample in cases {
                async let short: Void = recognize(sample, silenceMS: 400, round: round)
                async let long: Void = recognize(sample, silenceMS: 700, round: round)
                _ = try await (short, long)
            }
        }
    }

    static func main() async {
        defer { FlowLog.flush() }
        do { try await run() }
        catch {
            FlowLog.flush()
            print("VAD comparison failed", String(describing: type(of: error)), (error as NSError).code)
            exit(1)
        }
    }
}
