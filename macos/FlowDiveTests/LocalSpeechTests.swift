import AVFoundation
import XCTest
@testable import FlowDive

final class LocalSpeechTests: XCTestCase {
    // Render speech locally to a temporary WAV. No input device or speaker is used.
    private func fixture(in home: URL) throws -> Data {
        let file = home.appendingPathComponent("command.wav")
        let speech = Process()
        speech.executableURL = URL(fileURLWithPath: "/usr/bin/say")
        speech.arguments = ["-v", "Tingting", "-o", file.path, "--file-format=WAVE",
                            "--data-format=LEI16@16000", "打开计算器"]
        try speech.run()
        speech.waitUntilExit()
        XCTAssertEqual(speech.terminationStatus, 0)
        let wav = try AVAudioFile(forReading: file, commonFormat: .pcmFormatInt16, interleaved: false)
        let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: wav.processingFormat,
                                                   frameCapacity: AVAudioFrameCount(wav.length)))
        try wav.read(into: buffer)
        let data = Data(bytes: try XCTUnwrap(buffer.int16ChannelData)[0], count: Int(buffer.frameLength) * 2)
        return data + Data(count: 32000)
    }

    @MainActor
    func testSyntheticUtteranceThroughAgentAfterInterrupt() async throws {
        var env = ProcessInfo.processInfo.environment
        try XCTSkipUnless(env["FLOWDIVE_TEST_LOCAL_ASR"] == "1", "Requires local speech models and FLOWDIVE_PYTHON")
        let files = FileManager.default
        let models = URL(fileURLWithPath: ((env["FLOWDIVE_HOME"] ?? "~/.flowdive") as NSString).expandingTildeInPath)
            .appendingPathComponent("models")
        let home = files.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try files.createDirectory(at: home, withIntermediateDirectories: false)
        defer { try? files.removeItem(at: home) }
        try files.createSymbolicLink(at: home.appendingPathComponent("models"), withDestinationURL: models)
        let pcm = try fixture(in: home)
        env["FLOWDIVE_HOME"] = home.path
        env["FLOWDIVE_LOG_DIR"] = home.appendingPathComponent("logs").path
        env["FLOWDIVE_INFERENCE_URL"] = "http://127.0.0.1:1/v1"
        env["DASHSCOPE_API_KEY"] = ""
        let agent = AgentProcess()
        var socket: SessionSocket?
        var feed: Task<Void, Never>?
        var started = ContinuousClock.now
        let speech = SpeechController(localInput: {
            let (stream, sink) = AsyncStream.makeStream(of: MicrophoneBlock.self)
            feed?.cancel()
            started = .now
            feed = Task {
                for offset in stride(from: 0, to: pcm.count, by: 960) {
                    if Task.isCancelled { return }
                    let chunk = pcm.subdata(in: offset..<min(offset + 960, pcm.count))
                    sink.yield(MicrophoneBlock(bytes: chunk, endMS: UInt64(Date().timeIntervalSince1970 * 1000)))
                    try? await Task.sleep(for: .milliseconds(30))
                }
            }
            return stream
        })
        defer {
            feed?.cancel()
            speech.stop()
            socket?.close()
            agent.stop()
        }
        let done = expectation(description: "One final on the second stream")
        var starts: [String] = [], finals: [String] = []
        speech.onBegan = { [weak speech] in
            guard let speech, let socket, let stream = speech.streamID else { return }
            starts.append(stream)
            print("Local speech began after", FlowLog.elapsed(started), "ms")
            if starts.count == 1 {
                speech.stop()
                speech.startLocal(socket)
                XCTAssertNotEqual(speech.streamID, stream)
            }
        }
        speech.onFinal = { [weak speech] text in
            finals.append(text.filter(\.isLetter))
            print("Local speech final after", FlowLog.elapsed(started), "ms", text)
            speech?.stop()
            socket?.send(ClientEvent(type: "history"))
        }
        speech.onError = { message in XCTFail(message); done.fulfill() }
        speech.onUnconfirmed = { _ in XCTFail("No final"); done.fulfill() }
        try agent.start(environment: env) { port, token in
            socket = SessionSocket(port: port, token: token) { event in
                switch event.type {
                case "ready":
                    if let socket { speech.startLocal(socket) }
                case "asr":
                    speech.receive(event)
                case "history":
                    XCTAssertNil(speech.streamID)
                    done.fulfill()
                default:
                    XCTFail("Unexpected event " + event.type)
                }
            } failed: { XCTFail("Disconnected"); done.fulfill() }
        } failed: { message in XCTFail(message); done.fulfill() }
        await fulfillment(of: [done], timeout: 30)
        XCTAssertEqual(starts.count, 2)
        XCTAssertEqual(finals, ["打开计算器"])
    }
}
