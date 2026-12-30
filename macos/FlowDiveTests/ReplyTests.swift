import XCTest
@testable import FlowDive

final class ReplyTests: XCTestCase {
    @MainActor
    func testReviewPreservesStreamedAnswer() {
        let model = SessionModel()
        let turn = model.startEvent("通过率是多少？").turn
        model.receive(ServerEvent(type: "reply", turn: turn, state: "say", text: "通过率为 85%。"))
        XCTAssertEqual(model.status, "通过率为 85%。")
        let answer = "通过率为 85%。共验收 80 项，通过了 68 项。"
        model.receive(ServerEvent(type: "status", turn: turn, state: "say", text: answer))
        XCTAssertEqual(model.status, answer)
        XCTAssertEqual(model.page, .answer)
        model.receive(ServerEvent(type: "status", turn: turn, state: "done", text: "已完成"))
        XCTAssertEqual(model.state, "done")
        XCTAssertEqual(model.status, answer)
        XCTAssertEqual(model.page, .answer)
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
}
