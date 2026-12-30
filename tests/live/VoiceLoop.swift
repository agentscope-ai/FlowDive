import AppKit

/// An opt-in cloud check. Only test pixels and synthesized audio leave the process.
@main @MainActor
struct VoiceLoop {
    static func recognize(_ data: Data) async throws -> String {
        guard let socket = RealtimeSocket(model: "qwen3-asr-flash-realtime") else {
            throw DiveError("Missing DASHSCOPE_API_KEY")
        }
        let queue = AsyncStream.makeStream(of: Data.self)
        var sender: Task<Void, Never>?
        var heard = false
        var complete = false
        var transcript = ""
        defer {
            sender?.cancel()
            queue.continuation.finish()
            socket.close()
        }
        do {
            try await socket.listen(packets: {
                sender = Task {
                    let pcm = data + Data(count: 96000)
                    for offset in stride(from: 0, to: pcm.count, by: 640) {
                        if Task.isCancelled { return }
                        queue.continuation.yield(pcm.subdata(in: offset..<min(pcm.count, offset + 640)))
                        try? await Task.sleep(for: .milliseconds(20))
                    }
                    complete = true
                    socket.close()
                }
                return queue.stream
            }) { event in
                switch event {
                case .began: heard = true
                case .partial: break
                case .unconfirmed: socket.close()
                case .final(let text):
                    // One synthesized utterance can include several server VAD segments.
                    transcript += text
                }
            }
        } catch {
            if !complete || transcript.isEmpty { throw error }
        }
        guard heard, !transcript.isEmpty else { throw DiveError("No ASR speech boundaries") }
        return transcript
    }

    static func synthesize(_ phrases: AsyncStream<String>, since: Date? = nil) async throws -> Data {
        guard let socket = RealtimeSocket(model: "qwen3-tts-flash-realtime") else {
            throw DiveError("Missing DASHSCOPE_API_KEY")
        }
        defer { socket.close() }
        var pcm = Data()
        try await socket.synthesize(phrases) { chunk in
            guard chunk.count.isMultiple(of: 2) else { throw SpeechError.protocolError }
            if pcm.isEmpty, let since {
                print("First answer PCM", Int(Date().timeIntervalSince(since) * 1000), "ms")
            }
            pcm.append(chunk)
        }
        guard !pcm.isEmpty else { throw DiveError("Empty TTS reply") }
        return pcm
    }

    static func run() async throws {
        let question = AsyncStream.makeStream(of: String.self)
        question.continuation.yield("请用两句话回答，第一句说出图中方块的颜色，第二句说测试结束。")
        question.continuation.finish()
        let text = try await recognize(synthesize(question.stream))
        print("ASR + VAD", text)
        guard text.contains("颜色") else { throw DiveError("Unexpected ASR result") }

        let image = NSImage(size: NSSize(width: 640, height: 384), flipped: false) { bounds in
            NSColor.white.setFill()
            bounds.fill()
            NSColor.blue.setFill()
            NSRect(x: 180, y: 52, width: 280, height: 280).fill()
            return true
        }
        guard let data = image.tiffRepresentation, let bitmap = NSBitmapImageRep(data: data),
              let jpeg = bitmap.representation(using: .jpeg, properties: [:]) else { throw SpeechError.audio }
        let agent = AgentProcess()
        let home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        var socket: SessionSocket?
        var env = ProcessInfo.processInfo.environment
        env["FLOWDIVE_HOME"] = home.path
        let events = AsyncStream.makeStream(of: ServerEvent.self)
        let answers = AsyncStream.makeStream(of: String.self)
        var output: Task<Data, Error>?
        defer {
            answers.continuation.finish()
            output?.cancel()
            socket?.close()
            agent.stop()
            try? FileManager.default.removeItem(at: home)
        }
        try agent.start(environment: env) { port, token in
            socket = SessionSocket(port: port, token: token) { event in
                events.continuation.yield(event)
            } failed: { events.continuation.finish() }
        } failed: { _ in events.continuation.finish() }
        let turn = UUID().uuidString
        var progress = SpeechProgress()
        var previews = 0
        var spoken = ""
        var answered = false
        var started = Date()
        for await event in events.stream {
            switch event.type {
            case "ready":
                started = Date()
                socket?.send(ClientEvent(type: "start", turn: turn, text: text, model: AgentModel.deepSeek.rawValue))
            case "capture":
                socket?.send(ClientEvent(type: "frame", turn: turn, request: event.request,
                                         frame: UUID().uuidString.lowercased(), jpeg: jpeg.base64EncodedString(),
                                         width: bitmap.pixelsWide, height: bitmap.pixelsHigh))
            case "status" where event.state == "thinking": continue
            case "status" where event.state == "done":
                guard event.turn == turn, answered, let pcm = try await output?.value else {
                    throw DiveError("Missing reviewed reply")
                }
                let transcript = try await recognize(pcm)
                print("Reply ASR", transcript)
                guard transcript.contains("蓝"), transcript.contains("结束") else {
                    throw DiveError("Incomplete audio reply")
                }
                print("PASS · previews", previews, "reply PCM bytes", pcm.count)
                return
            case "speech", "status":
                guard !answered, event.turn == turn, event.state == "say", let answer = event.text,
                      let suffix = progress.append(state: "say", text: answer) else {
                    throw DiveError("Invalid reply \(event.state ?? "") \(event.text ?? "")")
                }
                if output == nil { output = Task { try await synthesize(answers.stream, since: started) } }
                for part in RealtimeSocket.sentences(suffix) { answers.continuation.yield(part) }
                spoken += suffix
                print(event.type, Int(Date().timeIntervalSince(started) * 1000), "ms", answer)
                if event.type == "speech" { previews += 1; continue }
                answers.continuation.finish()
                guard previews > 0, answer == spoken, answer.contains("蓝"), answer.contains("结束") else {
                    throw DiveError("Incomplete speech")
                }
                answered = true
            default: throw DiveError("Unexpected event, no action executed")
            }
        }
        throw DiveError("Early disconnect")
    }

    static func main() async {
        let deadline = Task {
            try await Task.sleep(for: .seconds(90))
            exit(2)
        }
        defer { deadline.cancel() }
        do { try await run() }
        catch {
            print("Voice check failed", error)
            exit(1)
        }
    }
}
