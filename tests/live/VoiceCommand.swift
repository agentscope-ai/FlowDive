import AppKit

/// Live TTS → VAD → local preview → ASR → DashScope. Only an explicit flag can activate the test app.
@main @MainActor
struct VoiceCommand {
    static func run() async throws {
        guard let tts = RealtimeSocket(model: "qwen3-tts-flash-realtime"),
              let asr = RealtimeSocket(model: "qwen3-asr-flash-realtime") else {
            throw DiveError("Missing DASHSCOPE_API_KEY")
        }
        let delayed = CommandLine.arguments.contains("--delay-vad")
        let screen = try VoiceFixture.screen()

        let agent = AgentProcess()
        let home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        var env = ProcessInfo.processInfo.environment
        env["FLOWDIVE_HOME"] = home.path
        let (events, sink) = AsyncThrowingStream<ServerEvent, Error>.makeStream()
        var socket: SessionSocket?
        var listener, sender: Task<Void, Never>?
        let deadline = Task {
            try await Task.sleep(for: .seconds(60))
            sink.finish(throwing: DiveError("Voice command timed out"))
            tts.close()
            asr.close()
        }
        defer {
            deadline.cancel()
            listener?.cancel()
            sender?.cancel()
            asr.close()
            tts.close()
            socket?.close()
            agent.stop()
            try? FileManager.default.removeItem(at: home)
            FlowLog.flush()
        }
        let phrase = AsyncStream<String> { $0.yield("打开QQ音乐"); $0.finish() }
        var pcm = Data()
        try await tts.synthesize(phrase) { pcm.append($0) }
        guard !pcm.isEmpty else { throw DiveError("Empty synthesized command") }
        pcm.append(Data(count: 96_000))
        try agent.start(environment: env) { port, token in
            socket = SessionSocket(port: port, token: token) { sink.yield($0) }
                failed: { sink.finish(throwing: DiveError("Agent disconnected")) }
        } failed: { sink.finish(throwing: DiveError($0)) }

        let turn = UUID().uuidString.lowercased()
        var began = false, submitted = false
        var frames = [String]()
        for try await event in events {
            guard event.type == "ready" || event.turn == turn else { throw DiveError("Wrong turn") }
            switch event.type {
            case "ready":
                listener = Task {
                    do {
                        try await asr.listen(packets: {
                            let (stream, audio) = AsyncStream<Data>.makeStream()
                            sender = Task {
                                for offset in stride(from: 0, to: pcm.count, by: 640) {
                                    if Task.isCancelled { return }
                                    audio.yield(pcm.subdata(in: offset..<min(pcm.count, offset + 640)))
                                    try? await Task.sleep(for: .milliseconds(20))
                                }
                                audio.finish()
                            }
                            return stream
                        }, silenceMS: delayed ? 5000 : RealtimeSocket.defaultSilenceMS) { speech in
                            if case .began = speech, !began {
                                began = true
                                socket?.send(ClientEvent(type: "prefill", turn: turn))
                            } else if case .partial = speech {
                                return
                            } else if case .final(let text) = speech, began, frames.count == 1, !submitted {
                                submitted = true
                                print("ASR final", text)
                                socket?.send(ClientEvent(type: "start", turn: turn, text: text, model: AgentModel.deepSeek.rawValue))
                                asr.close()
                            } else {
                                sink.finish(throwing: DiveError("Unconfirmed or out-of-order speech"))
                            }
                        }
                    } catch {
                        if !submitted { sink.finish(throwing: error) }
                    }
                }
            case "capture":
                guard began, frames.count == (submitted ? 1 : 0), let request = event.request else {
                    throw DiveError("Expected one preview and one fresh capture")
                }
                let frame = UUID().uuidString.lowercased()
                frames.append(frame)
                socket?.send(ClientEvent(type: "frame", turn: turn, request: request, frame: frame,
                                         jpeg: screen.jpeg, width: screen.width, height: screen.height))
            case "status" where event.state == "thinking": continue
            case "action":
                socket?.send(ClientEvent(type: "stop"))
                guard submitted, frames.count == 2, event.frame == frames.last,
                      event.action?.verb == "open", event.action?.text == "QQ音乐" else {
                    throw DiveError("Expected open:QQ音乐, got \(event.action?.verb ?? "no action")")
                }
                FlowLog.info("test.voice_command", ["turn": turn, "verb": "open", "frames": frames.count])
                guard CommandLine.arguments.contains("--activate-qq-music") else {
                    print("PASS · prefill → start → open:QQ音乐 · no action executed")
                    return
                }
                let target = try await OpenTarget.installedApplication("QQ音乐")
                guard target.path == "/Applications/QQMusic.app",
                      Bundle(url: target)?.bundleIdentifier == "com.tencent.QQMusicMac" else {
                    throw DiveError("Unexpected test application")
                }
                let result = try await OpenTarget.application("QQ音乐").open()
                let deadline = ContinuousClock.now.advanced(by: .seconds(2))
                while NSWorkspace.shared.frontmostApplication?.bundleIdentifier != "com.tencent.QQMusicMac" {
                    guard ContinuousClock.now < deadline else { throw DiveError("QQ Music did not reach the foreground") }
                    try await Task.sleep(for: .milliseconds(80))
                }
                print("PASS · prefill → start → open:QQ音乐 ·", result)
                return
            default: throw DiveError("Unexpected \(event.type) \(event.state ?? "")")
            }
        }
        throw DiveError("Missing action")
    }

    static func main() async {
        do { try await run() }
        catch {
            print("Voice command failed", error.localizedDescription)
            exit(1)
        }
    }
}
