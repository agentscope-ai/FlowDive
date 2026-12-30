import Foundation
import XCTest
@testable import FlowDive

@MainActor
private final class RecordedTransport: LocalSpeechTransport {
    var events: [ClientEvent] = []
    var packets: [Data] = []
    func send(_ event: ClientEvent) { events.append(event) }
    func sendAudio(_ packet: Data, stream: UUID) { packets.append(packet) }
}

final class RecognitionTests: XCTestCase {
    func testMicrophoneFramingUsesOneUUIDAndExactThirtyMillisecondChunks() throws {
        let id = try XCTUnwrap(UUID(uuidString: "01234567-89ab-cdef-0123-456789abcdef"))
        var frames = MicrophonePackets(stream: id)
        var sent: [Data] = []
        let pcm = Data((0..<1920).map { UInt8(truncatingIfNeeded: $0) })
        frames.append(MicrophoneBlock(bytes: pcm.prefix(320), endMS: 1010)) { sent.append($0) }
        XCTAssertTrue(sent.isEmpty)
        frames.append(MicrophoneBlock(bytes: pcm.dropFirst(320), endMS: 1060)) { sent.append($0) }
        XCTAssertEqual(sent.count, 2)
        for (i, packet) in sent.enumerated() {
            XCTAssertEqual(packet.count, 988)
            XCTAssertEqual(packet.prefix(16), Data([1,35,69,103,137,171,205,239,1,35,69,103,137,171,205,239]))
            XCTAssertEqual(UInt32(bigEndian: packet.withUnsafeBytes { $0.loadUnaligned(fromByteOffset: 16, as: UInt32.self) }), UInt32(i))
            XCTAssertEqual(UInt64(bigEndian: packet.withUnsafeBytes { $0.loadUnaligned(fromByteOffset: 20, as: UInt64.self) }), UInt64(1000 + i * 30))
            XCTAssertEqual(packet.dropFirst(28), pcm[(960*i)..<(960*(i+1))])
        }
    }

    @MainActor
    func testMusicDiscardsOnlyItsOwnPreviewAndReleasesTheNextCommand() throws {
        let speech = SpeechController()
        var finals: [String] = []
        var discarded = 0
        speech.onDiscard = { discarded += 1 }
        speech.onFinal = { finals.append($0) }
        speech.onUnconfirmed = { _ in XCTFail("Music must not stop the active task") }
        speech.start(RecordedTransport())
        let id = try XCTUnwrap(speech.streamID)
        speech.receive(ServerEvent(type: "asr", state: "started", stream: id))
        speech.receive(ServerEvent(type: "asr", state: "discarded", stream: UUID().uuidString))
        XCTAssertTrue(speech.busy)
        for _ in 0..<2 { speech.receive(ServerEvent(type: "asr", state: "discarded", stream: id)) }
        XCTAssertFalse(speech.busy)
        XCTAssertEqual(discarded, 1)
        speech.receive(ServerEvent(type: "asr", state: "started", stream: id))
        speech.receive(ServerEvent(type: "asr", state: "final", text: "暂停音乐", stream: id))
        XCTAssertEqual(finals, ["暂停音乐"])
    }

    @MainActor
    func testOnlyActiveStreamDeliversOneFinalPerUtterance() throws {
        let socket = RecordedTransport()
        let speech = SpeechController()
        var starts = 0, finals: [String] = [], errors: [String] = []
        speech.onBegan = { starts += 1 }
        speech.onFinal = { finals.append($0) }
        speech.onError = { errors.append($0) }
        speech.start(socket)
        let first = try XCTUnwrap(speech.streamID)
        speech.receive(ServerEvent(type: "asr", state: "started", stream: first.uppercased()))
        speech.receive(ServerEvent(type: "asr", state: "partial", text: "稍候", stream: first))
        speech.start(socket)
        XCTAssertEqual(first, speech.streamID)
        for _ in 0..<2 { speech.receive(ServerEvent(type: "asr", state: "final", text: "打开文档", stream: first)) }
        speech.start(socket)
        let second = try XCTUnwrap(speech.streamID)
        XCTAssertNotEqual(first, second)
        speech.receive(ServerEvent(type: "asr", state: "started", stream: first))
        speech.receive(ServerEvent(type: "asr", state: "error", text: "late", stream: first))
        speech.receive(ServerEvent(type: "asr", state: "final", text: "late", stream: first))
        XCTAssertEqual(speech.streamID, second)
        speech.receive(ServerEvent(type: "asr", state: "error", text: "missing", stream: second))
        XCTAssertNil(speech.streamID)
        XCTAssertEqual(finals, ["打开文档"])
        XCTAssertEqual(errors, ["missing"])
        XCTAssertEqual(starts, 1)
        XCTAssertFalse(speech.busy)
        XCTAssertEqual(socket.events.map(\.type), ["listen", "mute", "listen", "mute"])
        XCTAssertEqual(socket.events.map(\.stream), [first, first, second, second])
        XCTAssertTrue(socket.packets.isEmpty)
    }

    @MainActor
    func testPreferencesPersistWithoutStartingMicrophoneAndModelIsPinnedPerTurn() throws {
        let key = UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: key))
        defer { defaults.removePersistentDomain(forName: key) }
        let model = SessionModel(preferences: defaults, environment: [:])
        XCTAssertEqual(model.agentModel, .deepSeek)
        let first = model.startEvent("A")
        model.selectModel(.qwen38)
        model.setSlowReview(true)
        model.allowBackground(true)
        let second = model.startEvent("B", existing: "preview")
        XCTAssertEqual(first.model, "deepseek-v4.1-flash-1214")
        XCTAssertEqual(first.slow, false)
        XCTAssertEqual(second.slow, true)
        XCTAssertEqual(first.background, false)
        XCTAssertEqual(second.model, "qwen3.8-max")
        XCTAssertEqual(second.background, true)
        let reopened = SessionModel(preferences: defaults, environment: [:])
        XCTAssertEqual(reopened.agentModel, .qwen38)
        XCTAssertTrue(reopened.slowReview)
        XCTAssertFalse(reopened.background)
        XCTAssertFalse(model.microphone)
        XCTAssertFalse(reopened.microphone)
    }

    @MainActor
    func testConfiguredModelOverridesSavedChoice() throws {
        let suite = UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: suite))
        defer { defaults.removePersistentDomain(forName: suite) }
        defaults.set("qwen4-max", forKey: "foreground")
        let model = SessionModel(preferences: defaults, environment: [
            "FLOWDIVE_MODEL": "vendor/vision-v2", "FLOWDIVE_BASE_URL": "https://models.example/v1"
        ])
        XCTAssertEqual(model.modelHost, "models.example")
        XCTAssertEqual(model.startEvent("test").model, "vendor/vision-v2")
        XCTAssertEqual(defaults.string(forKey: "foreground"), "qwen4-max")
    }
}
