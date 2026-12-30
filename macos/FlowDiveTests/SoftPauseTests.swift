import CoreGraphics
import XCTest
@testable import FlowDive

final class SoftPauseTests: XCTestCase {
    func testPauseBeforeFirstPacketDoesNotAutoplay() {
        var playback = PlaybackProgress()
        playback.paused = true
        playback.queued += 640
        XCTAssertFalse(playback.canPlay)
        playback.paused = false
        XCTAssertTrue(playback.canPlay)
    }

    func testResumeInGapWaitsForNextPacket() {
        var playback = PlaybackProgress(queued: 640, played: 640, paused: true)
        playback.paused = false
        XCTAssertFalse(playback.canPlay)
        XCTAssertFalse(playback.complete)
        playback.queued += 3200
        XCTAssertTrue(playback.canPlay)
    }

    func testSynthesisCanFinishWhilePaused() {
        var playback = PlaybackProgress(queued: 3200, played: 640)
        playback.paused = true
        playback.queued += 3200
        playback.synthesized = true
        XCTAssertFalse(playback.canPlay)
        XCTAssertFalse(playback.complete)
        playback.paused = false
        XCTAssertEqual(playback.played, 640)
        XCTAssertTrue(playback.canPlay)
        playback.played += 5760
        XCTAssertFalse(playback.canPlay)
        XCTAssertTrue(playback.complete)
    }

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
        XCTAssertTrue(preview.hold(ServerEvent(type: "speech")))
        XCTAssertNil(preview.deferred)
        XCTAssertTrue(preview.hold(ServerEvent(type: "status", state: "thinking")))
        for kind in ["capture", "task", "action"] {
            XCTAssertFalse(preview.hold(ServerEvent(type: kind)))
        }
        XCTAssertEqual(preview.deferred?.state, "thinking")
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
