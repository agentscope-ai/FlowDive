import XCTest
@testable import FlowDive

final class SpeechBoundaryTests: XCTestCase {
    func testStandaloneFillersDoNotStartCommands() {
        let input = VoiceInput.command
        for text in Array(repeating: "嗯。", count: 7) + [" 嗯嗯！", "…", "啊", "呃", "哦", "唉", "Um?", " HMM. ", "uh"] {
            XCTAssertFalse(input.accepts(text), text)
        }
        for text in ["嗯，打开 Word。", "停", "继续", "是。", "好的", "No", "Um, open Word", "A"] {
            XCTAssertTrue(input.accepts(text), text)
        }
    }

    func testShortMusicArtifactsAreNotCommandsButRepliesSurvive() {
        for text in ["おう？", "いチ？", "あ？", "う.", "Yeah.", "Yes.", "对."] {
            XCTAssertFalse(VoiceInput.command.accepts(text), text)
            XCTAssertTrue(VoiceInput.reply.accepts(text), text)
        }
        for text in ["暂停", "停", "暂停音乐", "Yes, play music", "对，打开 Word"] {
            XCTAssertTrue(VoiceInput.command.accepts(text), text)
        }
    }

    func testOnlyCompletedQuestionAcceptsFillerReply() {
        var gate = DispatchGate()
        func input(_ state: String) -> VoiceInput {
            VoiceInput(state: state, activeTurn: gate.turn)
        }
        gate.start()
        XCTAssertFalse(input("ask").accepts("嗯。"))
        gate.stop()
        let reply = input("ask")
        gate.start()
        XCTAssertTrue(reply.accepts("嗯。"))
        XCTAssertTrue(reply.accepts("Hmm"))
        XCTAssertFalse(reply.accepts("……"))
        for state in ["thinking", "idle", "listening", "say", "hold", "error", "stopped"] {
            gate.stop()
            XCTAssertFalse(input(state).accepts("嗯。"), state)
        }
    }

    func testInterruptionAcceptsStopAndFollowUpWhileAnActionIsActive() {
        let input = VoiceInput(state: "thinking", activeTurn: "current")
        XCTAssertTrue(input.accepts("停。"))
        XCTAssertTrue(input.accepts("打开 Word"))
        XCTAssertFalse(input.accepts("嗯。"))
    }

    func testQuietRequiresStablePartialAndSendsFinishOnlyOnce() {
        var boundary = SpeechBoundary()
        boundary.begin(at: 100)
        boundary.revise("打开", at: 800)
        boundary.revise("打开音乐", at: 1100)
        boundary.revise("打开音乐", at: 2000)
        boundary.recordAudio(bytes: 1199 * 32, quiet: true)
        XCTAssertFalse(boundary.shouldFinish(at: 2700))
        boundary.recordAudio(bytes: 32, quiet: true)
        XCTAssertTrue(boundary.shouldFinish(at: 2701))
        XCTAssertFalse(boundary.shouldFinish(at: 3100))
        guard case .final("打开QQ音乐。") = boundary.result("打开QQ音乐。", at: 3100) else {
            return XCTFail("A real final must replace the preview")
        }
    }

    func testMissedFinalBecomesDraftAndNextUtteranceCanStart() {
        var boundary = SpeechBoundary()
        boundary.begin(at: 0)
        boundary.revise("打开", at: 300)
        boundary.recordAudio(bytes: 1500 * 32, quiet: true)
        XCTAssertFalse(boundary.shouldFinish(at: 1800))
        XCTAssertTrue(boundary.shouldFinish(at: 2200))
        boundary.stop(at: 3000)
        XCTAssertFalse(boundary.finalTimedOut(at: 4699))
        XCTAssertTrue(boundary.finalTimedOut(at: 4700))
        for response in [nil, "", " "] {
            guard case .unconfirmed("打开") = boundary.result(response, at: 3100) else {
                return XCTFail("A partial cannot authorize a desktop action")
            }
        }
        boundary.begin(at: 5000)
        XCTAssertTrue(boundary.partial.isEmpty)
        XCTAssertNil(boundary.finishing)
        XCTAssertEqual(boundary.quietMS, 0)
        XCTAssertFalse(boundary.finalTimedOut(at: 6000))
        guard case .final("取消") = boundary.result("取消", at: 5500) else { return XCTFail() }
    }

    func testServerStopWaitsForFinalWithoutRequestingFinish() {
        var boundary = SpeechBoundary()
        boundary.begin(at: 0)
        boundary.revise("暂停音乐", at: 300)
        boundary.recordAudio(bytes: 1200 * 32, quiet: true)
        boundary.stop(at: 1500)
        XCTAssertFalse(boundary.shouldFinish(at: 2000))
        XCTAssertNil(boundary.finishing)
        XCTAssertFalse(boundary.finalTimedOut(at: 3999))
        XCTAssertTrue(boundary.finalTimedOut(at: 4000))
        guard case .final("暂停音乐。") = boundary.result("暂停音乐。", at: 3999) else { return XCTFail() }
        guard case .unconfirmed("暂停音乐") = boundary.result("暂停音乐。", at: 4000) else { return XCTFail() }
    }

    func testLoudInputWithoutRecognitionProgressFailsClosed() {
        var boundary = SpeechBoundary()
        boundary.begin(at: 0)
        boundary.revise("发送", at: 1000)
        XCTAssertFalse(boundary.shouldFinish(at: 6900))
        XCTAssertTrue(boundary.shouldFinish(at: 7000))
        guard case .unconfirmed = boundary.result("发送", at: 7100) else { return XCTFail() }
    }

    func testQuietAudioBelongsOnlyToTheCurrentUtterance() {
        var boundary = SpeechBoundary()
        boundary.recordAudio(bytes: 37_000 * 32, quiet: true)
        XCTAssertFalse(boundary.shouldFinish(at: 37_000))
        boundary.begin(at: 37_000)
        XCTAssertEqual(boundary.quietMS, 0)

        var meter = InputMeter()
        let quiet = Data(repeating: 1, count: 32_000)
        for _ in 0..<2 {
            meter.append(quiet)
            XCTAssertTrue(meter.quiet)
            XCTAssertFalse(meter.silent)
            boundary.recordAudio(bytes: quiet.count, quiet: meter.quiet)
            meter.resetWindow()
        }
        XCTAssertEqual(boundary.quietMS, 2000)
        let loud = Data(repeating: 25, count: 640)
        meter.append(loud)
        XCTAssertFalse(meter.quiet)
        boundary.recordAudio(bytes: loud.count, quiet: meter.quiet)
        XCTAssertEqual(boundary.quietMS, 0)
        XCTAssertFalse(boundary.shouldFinish(at: 39_020))
    }
}
