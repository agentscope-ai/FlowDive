import CoreGraphics
import XCTest
@testable import FlowDive

final class SoftPauseTests: XCTestCase {
    func testOnlyStandaloneCancellationStopsTheAssistant() {
        for text in ["停。", " 停止操作！", "取消", "Stop!", "CANCEL"] {
            XCTAssertTrue(VoiceInput.cancelsTask(text), text)
        }
        for text in ["暂停音乐", "停止播放", "取消会议", "stop the music", "嗯", "是。"] {
            XCTAssertFalse(VoiceInput.cancelsTask(text), text)
        }
    }

    func testPreviewNeverBorrowsTheActiveFrame() {
        var gate = DispatchGate()
        let old = gate.start()
        gate.capture("request")
        XCTAssertTrue(gate.register(request: "request", frame: "old"))
        let preview = VoicePreview(input: .command, priorState: "thinking", priorStatus: "打开 Word")
        XCTAssertFalse(gate.consume(turn: preview.id, frame: "old", id: "action"))
        XCTAssertTrue(gate.accepts(old))
        gate.start(preview.id)
        XCTAssertFalse(gate.accepts(old))
        XCTAssertFalse(gate.consume(turn: preview.id, frame: "old", id: "action"))
    }

    func testPauseDefersStatusAndLeavesActionsToThePausedExecutor() {
        var preview = VoicePreview(input: .command, priorState: "thinking", priorStatus: "打开 Word")
        XCTAssertTrue(preview.hold(ServerEvent(type: "reply")))
        XCTAssertTrue(preview.deferred.isEmpty)
        XCTAssertTrue(preview.hold(ServerEvent(type: "status", state: "thinking")))
        for kind in ["capture", "task", "action"] {
            XCTAssertFalse(preview.hold(ServerEvent(type: kind)))
        }
        XCTAssertEqual(preview.deferred.compactMap(\.state), ["thinking"])
    }

    @MainActor
    func testDiscardedVoicePreviewRestoresFinalAnswerBeforeCompletion() {
        let model = SessionModel()
        let turn = model.startEvent("比较报价").turn
        model.receive(ServerEvent(type: "reply", turn: turn, state: "say", text: "青竹最便宜。"))
        model.beginPreview()
        let answer = "青竹最便宜。含运费总价 540 美元，比第二名少 276 美元。"
        model.receive(ServerEvent(type: "status", turn: turn, state: "say", text: answer))
        model.receive(ServerEvent(type: "status", turn: turn, state: "done", text: "已完成"))
        XCTAssertEqual(model.state, "listening")
        XCTAssertNil(model.page)

        model.discardPreview()
        XCTAssertEqual(model.state, "done")
        XCTAssertEqual(model.status, answer)
        XCTAssertEqual(model.page, .answer)
    }

    @MainActor
    func testLateReviewCannotCompleteAStoppedOrReplacedTurn() {
        let model = SessionModel()
        let first = model.startEvent("输入 FlowDive")
        model.receive(ServerEvent(type: "status", turn: first.turn, state: "thinking", text: "正在核对"))
        XCTAssertEqual(model.status, "正在核对")
        let late = ServerEvent(type: "status", turn: first.turn, state: "done", text: "已完成")
        model.stop()
        model.receive(late)
        XCTAssertEqual(model.state, "stopped")
        let second = model.startEvent("打开计算器")
        model.receive(late)
        XCTAssertEqual(model.state, "thinking")
        XCTAssertEqual(model.status, "打开计算器")
        model.receive(ServerEvent(type: "status", turn: second.turn, state: "done", text: "已完成"))
        XCTAssertEqual(model.state, "done")
    }

    @MainActor
    func testPausedExecutorExpiresBeforeCheckingDisplayOrPostingInput() async throws {
        let executor = ActionExecutor()
        executor.setPaused(true)
        let image = try XCTUnwrap(CGContext(data: nil, width: 16, height: 16, bitsPerComponent: 8,
            bytesPerRow: 64, space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)?.makeImage())
        let frame = ScreenFrame(display: 0, canvas: Canvas(CGRect(x: 0, y: 0, width: 16, height: 16)),
                                focus: WindowFocus(), image: image)
        do {
            _ = try await executor.execute(DesktopAction(verb: "noop"), on: frame,
                                           expires: .now.advanced(by: .milliseconds(30)))
            XCTFail("Expired action executed")
        } catch let error as DiveError {
            XCTAssertEqual(error.errorDescription, "动作已过期，未执行")
        }
    }
}
