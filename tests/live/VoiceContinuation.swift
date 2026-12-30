import Foundation

/// Two fragments on one live ASR stream and one conversation. Intercept every desktop action.
@main @MainActor
struct VoiceContinuation {
    static func trial(_ pcm: Data, second: Int, correction: Bool, gap: Int) async throws -> Bool {
        let screen = try VoiceFixture.screen()
        let home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        var env = ProcessInfo.processInfo.environment
        env["FLOWDIVE_HOME"] = home.path
        let agent = AgentProcess()
        let speech = SpeechController()
        let (events, sink) = AsyncThrowingStream<ServerEvent, Error>.makeStream()
        var socket: SessionSocket?
        var sender: Task<Void, Never>?
        let deadline = Task {
            try await Task.sleep(for: .seconds(40))
            sink.finish(throwing: DiveError("Voice continuation timed out"))
        }
        defer {
            deadline.cancel()
            sender?.cancel()
            speech.stop()
            socket?.close()
            agent.stop()
            try? FileManager.default.removeItem(at: home)
            FlowLog.flush()
        }

        var session = ""
        var turns = [String](), finals = [String](), trace = [String]()
        var actions: [(turn: Int, command: String)] = []
        var gate = DispatchGate()
        var failed = false, replayed = false, secondSent = false
        var firstAction = "none"
        var terminal: String?
        var received = [String]()
        let start = ContinuousClock.now
        func record(_ label: String) { trace.append("\(FlowLog.elapsed(start)):\(label)") }
        speech.onError = { sink.finish(throwing: DiveError($0)) }
        speech.onUnconfirmed = { _ in sink.finish(throwing: DiveError("Unconfirmed speech")) }
        speech.onBegan = {
            let turn = UUID().uuidString.lowercased()
            turns.append(turn)
            record("began")
            socket?.send(ClientEvent(type: "prefill", turn: turn))
        }
        speech.onFinal = { text in
            guard let turn = turns.last, turns.count == finals.count + 1, VoiceInput.command.accepts(text) else {
                sink.finish(throwing: DiveError("Missing or out-of-order final"))
                return
            }
            gate.start(turn)
            finals.append(text)
            record(text)
            socket?.send(ClientEvent(type: "start", turn: turn, text: text, model: AgentModel.deepSeek.rawValue))
        }
        try agent.start(environment: env) { port, token in
            socket = SessionSocket(port: port, token: token) { sink.yield($0) }
                failed: { sink.finish(throwing: DiveError("Agent disconnected")) }
        } failed: { sink.finish(throwing: DiveError($0)) }

        for try await event in events {
            switch event.type {
            case "ready":
                session = event.session ?? ""
                speech.start {
                    let (stream, audio) = AsyncStream<Data>.makeStream()
                    sender = Task {
                        await VoiceFixture.replay(pcm, to: audio, marker: second) {
                            secondSent = true
                            record("second-packet")
                        }
                        if Task.isCancelled { return }
                        speech.stop()
                        replayed = true
                        if terminal == turns.last { sink.finish() }
                    }
                    return stream
                }
            case "capture":
                guard let request = event.request else { throw DiveError("Missing capture ID") }
                let frame = UUID().uuidString.lowercased()
                if gate.accepts(event.turn) {
                    gate.capture(request)
                    guard gate.register(request: request, frame: frame) else { throw DiveError("Stale frame") }
                }
                socket?.send(ClientEvent(type: "frame", turn: event.turn, request: request,
                                         frame: frame, jpeg: screen.jpeg,
                                         width: screen.width, height: screen.height))
            case "action":
                guard let turn = event.turn, turn == turns.last, turns.count == finals.count,
                      let id = event.id, let frame = event.frame, let action = event.action,
                      gate.consume(turn: turn, frame: frame, id: id) else {
                    throw DiveError("Stale or unbound action")
                }
                if turns.count == 1 { firstAction = secondSent ? "before-vad" : "before-audio" }
                let command = "\(action.verb):\(action.text ?? "")"
                record(command)
                actions.append((turns.count, command))
                received.append(id)
                socket?.send(ClientEvent(type: "receipt", turn: event.turn, id: id,
                                         text: "Test only", outcome: .notRun))
            case "speech", "status":
                if event.endsTurn {
                    terminal = event.turn
                    if replayed, terminal == turns.last { sink.finish() }
                    record("\(event.state ?? "")-\(event.text ?? "")")
                }
                if event.type == "speech" { record("speech-\(event.state ?? "")") }
                if event.state == "error" { failed = true }
            default: throw DiveError("Unexpected \(event.type)")
            }
        }
        let journal = home.appendingPathComponent("sessions/\(session)/events.jsonl")
        let rows = try Data(contentsOf: journal).split(separator: 10).compactMap {
            try JSONSerialization.jsonObject(with: Data($0)) as? [String: Any]
        }
        let users = rows.filter { $0["kind"] as? String == "user" }.compactMap { $0["text"] as? String }
        let dispatched = rows.filter { $0["kind"] as? String == "dispatched" }.compactMap { $0["action"] as? String }
        let expected = correction ? "打开计算器不对改成备忘录" : "请帮我打开备忘录"
        let transcript = finals.joined().filter { $0.isLetter || $0.isNumber }
        let early = actions.dropLast()
        let ok = !failed && users == finals && received == dispatched && turns.count == finals.count
            && turns.count >= 2 && transcript == expected
            && actions.last?.turn == turns.count && ["open:备忘录", "open:Notes"].contains(actions.last?.command)
            && (early.isEmpty || (correction && early.count == 1 && early.first?.turn == 1
                                  && ["open:计算器", "open:Calculator"].contains(early.first?.command)))
        print(ok ? "PASS" : "FAIL", correction ? "correction" : "completion", gap, "ms",
              "users=\(users.count)", "early=\(firstAction)", "exact=\(transcript == expected)", trace.joined(separator: " "))
        fflush(stdout)
        return ok
    }

    static func run() async throws {
        let open = try await VoiceFixture.synthesize("请帮我打开")
        let notes = try await VoiceFixture.synthesize("备忘录")
        let calculator = try await VoiceFixture.synthesize("打开计算器")
        let revision = try await VoiceFixture.synthesize("不对，改成备忘录")
        let lead = Data(count: 600 * VoiceFixture.bytesPerMS)
        var failures = 0
        for gap in [250, 500, 1000] {
            let silence = Data(count: gap * VoiceFixture.bytesPerMS)
            for correction in [false, true] {
                let first = lead + (correction ? calculator : open) + silence
                let pcm = first + (correction ? revision : notes)
                if try await !trial(pcm, second: first.count, correction: correction, gap: gap) { failures += 1 }
            }
        }
        if failures > 0 { throw DiveError("\(failures) failed trials") }
    }

    static func main() async {
        do { try await run() }
        catch {
            print("Voice continuation failed", error.localizedDescription)
            exit(1)
        }
    }
}
