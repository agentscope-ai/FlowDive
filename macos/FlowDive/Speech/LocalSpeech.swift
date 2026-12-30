import Foundation

/// Three seconds of zeroed PCM usually means a muted input device.
struct InputMeter {
    private var silentBytes = 0
    var silent: Bool { silentBytes >= 3 * 32_000 }

    mutating func append(_ data: Data) {
        silentBytes = data.allSatisfy { $0 == 0 } ? silentBytes + data.count : 0
    }
}

struct MicrophoneBlock: Sendable {
    let bytes: Data
    let endMS: UInt64
}

/// Local transport uses 30 ms of mono 16 kHz PCM16 per message.
struct MicrophonePackets {
    static let payload = 960
    let stream: UUID
    private var pending = Data()
    private var sequence: UInt32 = 0

    init(stream: UUID) { self.stream = stream }

    mutating func append(_ block: MicrophoneBlock, send: (Data) throws -> Void) rethrows {
        pending.append(block.bytes)
        while pending.count >= Self.payload {
            let startMS = block.endMS - UInt64(pending.count / 32)
            var frame = Data(capacity: 28 + Self.payload)
            withUnsafeBytes(of: stream.uuid) { frame.append(contentsOf: $0) }
            withUnsafeBytes(of: sequence.bigEndian) { frame.append(contentsOf: $0) }
            withUnsafeBytes(of: startMS.bigEndian) { frame.append(contentsOf: $0) }
            frame.append(pending.prefix(Self.payload))
            try send(frame)
            sequence &+= 1
            pending.removeFirst(Self.payload)
        }
    }
}

@MainActor
final class LocalSpeech {
    let id = UUID()
    var streamID: String { id.uuidString.lowercased() }
    private let transport: LocalSpeechTransport
    private var capture: Task<Void, Never>?

    init(transport: LocalSpeechTransport) {
        self.transport = transport
        transport.send(ClientEvent(type: "listen", stream: streamID))
    }

    func start(source: @escaping () async throws -> AsyncStream<MicrophoneBlock>,
               input: @escaping (Bool) -> Void, failed: @escaping (String) -> Void) {
        guard capture == nil else { return }
        capture = Task { [self] in
            do {
                try Task.checkCancellation()
                let blocks = try await source()
                var packets = MicrophonePackets(stream: id)
                var meter = InputMeter()
                var silent: Bool?
                for await block in blocks {
                    try Task.checkCancellation()
                    try packets.append(block) { try transport.sendAudio($0, stream: id) }
                    meter.append(block.bytes)
                    if meter.silent != silent {
                        silent = meter.silent
                        input(meter.silent)
                    }
                }
                if !Task.isCancelled { throw SpeechError.audio }
            } catch {
                if !Task.isCancelled {
                    failed((error as? SpeechError)?.message ?? localized("麦克风不可用", "Microphone unavailable"))
                }
            }
        }
    }

    func stop() {
        capture?.cancel()
        capture = nil
        transport.send(ClientEvent(type: "mute", stream: streamID))
    }
}
