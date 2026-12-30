import XCTest
@testable import FlowDive

final class VoiceInputTests: XCTestCase {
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
}
