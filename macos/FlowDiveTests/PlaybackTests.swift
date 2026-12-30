import XCTest
@testable import FlowDive

final class PlaybackTests: XCTestCase {
    @MainActor
    func testReviewFinishesWithoutReplacingOrReplayingTheAnswer() throws {
        let key = UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: key))
        defer { defaults.removePersistentDomain(forName: key) }
        defaults.set(true, forKey: "speechEnabled")
        let speech = SpeechController()
        let model = SessionModel(preferences: defaults, speech: speech)
        let turn = model.startEvent("通过率是多少？").turn
        model.receive(ServerEvent(type: "speech", turn: turn, state: "say", text: "通过率为 85%。"))
        let stream = speech.playbackID
        XCTAssertTrue(stream != nil || model.playbackError != nil)
        let answer = "通过率为 85%。共验收 80 项，通过了 68 项。"
        model.receive(ServerEvent(type: "status", turn: turn, state: "say", text: answer))
        XCTAssertEqual(model.status, answer)
        XCTAssertEqual(model.page, .answer)
        model.receive(ServerEvent(type: "status", turn: turn, state: "done", text: "已完成"))
        XCTAssertEqual(model.state, "done")
        XCTAssertEqual(model.status, answer)
        XCTAssertEqual(model.page, .answer)
        XCTAssertEqual(speech.playbackID, stream)
        model.receive(ServerEvent(type: "status", turn: turn, state: "thinking", text: "迟到"))
        XCTAssertEqual(model.status, answer)
        model.close()
    }

    @MainActor
    func testReviewCanContinueAndAskWithinTheSameTurn() {
        let model = SessionModel()
        let turn = model.startEvent("算通过率并更新 PPT").turn
        model.receive(ServerEvent(type: "status", turn: turn, state: "say", text: "验收 80 项，通过 68 项，通过率为 85%。"))
        XCTAssertEqual(model.page, .answer)
        model.receive(ServerEvent(type: "status", turn: turn, state: "thinking", text: "正在观察"))
        XCTAssertEqual(model.state, "thinking")
        XCTAssertNil(model.page)
        model.receive(ServerEvent(type: "status", turn: turn, state: "ask", text: "要更新哪一份？"))
        model.receive(ServerEvent(type: "status", turn: turn, state: "done", text: "迟到"))
        XCTAssertEqual(model.state, "ask")
        XCTAssertEqual(model.status, "要更新哪一份？")
        model.close()
    }

    @MainActor
    func testSpeechIsOptInAndIndependentOfMicrophone() throws {
        let key = UUID().uuidString
        let defaults = try XCTUnwrap(UserDefaults(suiteName: key))
        defer { defaults.removePersistentDomain(forName: key) }
        let speech = SpeechController()
        let model = SessionModel(preferences: defaults, speech: speech)
        XCTAssertFalse(model.speechEnabled)
        for preview in [nil, "voice-preview"] as [String?] {
            let turn = model.startEvent("问题", existing: preview).turn
            model.receive(ServerEvent(type: "status", turn: turn, state: "ask", text: "继续吗？"))
            XCTAssertEqual(model.status, "继续吗？")
            XCTAssertNil(speech.playbackID)
            XCTAssertNil(model.playbackError)
        }

        model.setSpeechEnabled(true)
        XCTAssertTrue(SessionModel(preferences: defaults).speechEnabled)
        XCTAssertFalse(model.microphone)
        let turn = model.startEvent("键盘提问").turn
        model.receive(ServerEvent(type: "speech", turn: turn, state: "say", text: "第一句。"))
        // Everything here is synchronous. Cancel before the socket task gets a chance to run.
        let stream = speech.playbackID
        XCTAssertTrue(stream != nil || model.playbackError != nil)
        XCTAssertNil(model.recognitionError)
        XCTAssertNil(speech.streamID)
        model.listen(false)
        XCTAssertEqual(speech.playbackID, stream)
        model.setSpeechEnabled(false)
        XCTAssertNil(speech.playbackID)
        XCTAssertNil(model.playbackError)
        XCTAssertFalse(SessionModel(preferences: defaults).speechEnabled)
        model.setSpeechEnabled(true)
        model.receive(ServerEvent(type: "status", turn: turn, state: "say", text: "第一句。第二句。"))
        XCTAssertEqual(model.status, "第一句。第二句。")
        XCTAssertNil(speech.playbackID)
        XCTAssertNil(model.playbackError)
        model.close()
    }

    func testShortEchoesDuringTheFirstPlaybackPackets() {
        for (reply, transcript) in [
            ("你是想暂停音乐，还是切换到别的歌曲？", "你是。"),
            ("我没听清，请再说一次。", "我没听。"),
            ("现在《渡》正在播放。", "现在。"),
            ("现在 QQ 音乐正在播放。", "现 在"),
            ("The screen is blue.", "THE screen!")
        ] {
            let playback = PlaybackEcho(sentence: reply, playedMS: 305)
            XCTAssertTrue(playback.matches(transcript), transcript)
            XCTAssertFalse(PlaybackEcho(sentence: reply, playedMS: 0).matches(transcript))
        }
    }

    func testEchoWindowDoesNotSilenceOtherCommandsOrSearchFutureSpeech() {
        let reply = "现在打开音乐播放器，然后搜索蓝色天空。"
        let first = PlaybackEcho(sentence: reply, playedMS: 305)
        for text in ["是", "嗯", "暂停音乐", "蓝色天空", "现在换个软件", "播放下一首", "好。"] {
            XCTAssertFalse(first.matches(text), text)
        }
        let later = PlaybackEcho(sentence: reply, playedMS: 2900)
        XCTAssertTrue(later.matches("蓝色天空"))
        XCTAssertFalse(later.matches("现在"))
        let stale = PlaybackEcho(sentence: reply, playedMS: 305, renderedAt: .now - .seconds(1))
        XCTAssertFalse(stale.isRecent)
        for text in ["停。", "停一下", "停止操作", "取消", "Stop!", "CANCEL"] {
            XCTAssertTrue(VoiceInput.cancelsTask(text))
            XCTAssertFalse(PlaybackEcho(sentence: text, playedMS: 500).matches(text))
        }
    }

    func testQuestionOffersCanBeRepeatedByTheUser() {
        let question = "你是想暂停音乐，还是切换到别的歌曲？"
        let preview = VoicePreview(input: .reply, priorState: "ask", priorStatus: question,
                                   echo: PlaybackEcho(sentence: question, playedMS: 900))
        XCTAssertTrue(preview.isEcho("你是。"))
        XCTAssertFalse(preview.isEcho("暂停音乐。"))
        XCTAssertFalse(preview.isEcho("切换到别的歌曲。"))
        XCTAssertFalse(VoicePreview(input: .reply, priorState: "ask", priorStatus: question).isEcho("你是。"))
    }

    @MainActor
    func testSilentPlaybackWithoutRecordingAndCancellation() async throws {
        try XCTSkipUnless(ProcessInfo.processInfo.environment["FLOWDIVE_TEST_OUTPUT"] == "1",
                          "Requires a Mac with an output device")
        let audio = SpeechAudio()
        defer { audio.stop() }
        let done = expectation(description: "Only replacement buffers finish")
        done.expectedFulfillmentCount = 3
        try audio.enqueue(Data(count: 640)) { XCTFail("Cleared buffer was counted as played") }
        audio.silence()
        for _ in 0..<3 { try audio.enqueue(Data(count: 640)) { done.fulfill() } }
        audio.play()
        await fulfillment(of: [done], timeout: 4)
    }
}
