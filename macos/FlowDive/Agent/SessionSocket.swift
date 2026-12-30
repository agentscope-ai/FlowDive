import Foundation

@MainActor
protocol LocalSpeechTransport: AnyObject {
    func send(_ event: ClientEvent)
    func sendAudio(_ packet: Data, stream: UUID) throws
}

/// A single writer preserves the order of stop, new turn and frame messages.
@MainActor
final class SessionSocket: LocalSpeechTransport {
    private enum Outbound {
        case event(ClientEvent)
        case audio(Data, UUID)
    }

    private var microphone: UUID?
    private var pendingAudio = 0
    private let socket: URLSessionWebSocketTask
    private let outbound: AsyncStream<Outbound>.Continuation
    private var reader, writer: Task<Void, Never>?

    init(port: Int, token: String, receive: @escaping (ServerEvent) -> Void, failed: @escaping () -> Void) {
        var request = URLRequest(url: URL(string: "ws://127.0.0.1:\(port)/api/session")!)
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        let ws = URLSession.shared.webSocketTask(with: request)
        socket = ws
        let queue = AsyncStream.makeStream(of: Outbound.self)
        outbound = queue.continuation
        FlowLog.info("socket.connect", ["port": port])
        ws.resume()

        writer = Task { [weak self] in
            let encoder = JSONEncoder()
            encoder.outputFormatting = [.withoutEscapingSlashes]
            do {
                for await item in queue.stream {
                    try Task.checkCancellation()
                    let message: ClientEvent
                    switch item {
                    case .audio(let packet, let id):
                        guard let self else { return }
                        pendingAudio -= 1
                        if microphone == id { try await ws.send(.data(packet)) }
                        continue
                    case .event(let event):
                        message = event
                    }
                    let data = try encoder.encode(message)
                    let start = ContinuousClock.now
                    try await ws.send(.string(String(decoding: data, as: UTF8.self)))
                    FlowLog.debug("socket.sent", ["kind": message.type, "turn": message.turn, "request": message.request,
                                                  "frame": message.frame, "id": message.id, "session": message.session,
                                                  "task": message.task, "outcome": message.outcome?.rawValue,
                                                  "model": message.model, "stream": message.stream,
                                                  "bytes": data.count,
                                                  "elapsed_ms": FlowLog.elapsed(start)])
                }
            } catch {
                if !Task.isCancelled {
                    FlowLog.error("socket.send_failed", ["code": (error as NSError).code])
                    failed()
                }
            }
        }
        reader = Task {
            let decoder = JSONDecoder()
            do {
                while !Task.isCancelled {
                    guard case let .string(text) = try await ws.receive() else {
                        throw DiveError("无法识别服务消息")
                    }
                    try Task.checkCancellation()
                    let message = try decoder.decode(ServerEvent.self, from: Data(text.utf8))
                    FlowLog.debug("socket.received", ["kind": message.type, "turn": message.turn, "request": message.request,
                                                      "frame": message.frame, "id": message.id, "state": message.state,
                                                      "session": message.session, "task": message.task,
                                                      "stream": message.stream, "bytes": text.utf8.count])
                    receive(message)
                }
            } catch {
                if !Task.isCancelled {
                    FlowLog.error("socket.read_failed", ["code": (error as NSError).code, "close_code": ws.closeCode.rawValue])
                    failed()
                }
            }
        }
    }

    func send(_ event: ClientEvent) {
        if event.type == "listen" { microphone = event.stream.flatMap(UUID.init(uuidString:)) }
        if event.type == "mute" { microphone = nil }
        outbound.yield(.event(event))
    }

    func sendAudio(_ packet: Data, stream: UUID) throws {
        // Never build an unbounded queue or replay stale audio after a switch.
        guard stream == microphone, pendingAudio < 32 else { throw SpeechError.stalled }
        pendingAudio += 1
        outbound.yield(.audio(packet, stream))
    }

    func close() {
        FlowLog.info("socket.close")
        microphone = nil
        outbound.finish()
        reader?.cancel()
        writer?.cancel()
        socket.cancel(with: .goingAway, reason: nil)
    }
}
