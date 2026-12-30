import SwiftUI
import XCTest
@testable import FlowDive

final class TaskReminderTests: XCTestCase {
    @MainActor
    func testRemindersRespectExactTaskTurnAndSession() {
        let model = SessionModel()
        model.receive(ServerEvent(type: "ready", session: "s"))
        let request = model.startEvent("查找报价")
        func task(_ id: String, _ state: String, in session: String = "s") {
            let text = state == "running" ? "报价" : "私人回复"
            model.receive(ServerEvent(type: "task", session: session, state: state, text: text, task: id))
        }
        task("D2", "completed")
        XCTAssertNil(model.taskNotice)
        task("D7", "running")
        task("D71", "running")
        model.receive(ServerEvent(type: "status", turn: request.turn, state: "waiting", text: "等待", task: "D7"))
        model.receive(ServerEvent(type: "status", turn: "stale", state: "waiting", task: "D71"))
        task("D7", "completed")
        task("D71", "completed", in: "elsewhere")
        XCTAssertNil(model.taskNotice)
        task("D71", "completed")
        let expected = localized("D71 · 报价已完成", "D71 · 报价 completed")
        XCTAssertEqual(model.taskNotice, expected)
        task("D71", "completed")
        XCTAssertEqual(model.taskNotice, expected)
        XCTAssertEqual(model.status, "等待")
        XCTAssertNil(model.page)
        model.select()
        XCTAssertNil(model.taskNotice)
    }

    @MainActor
    func testReminderDoesNotChangeFocusOrBarWidth() {
        let model = SessionModel()
        model.receive(ServerEvent(type: "ready", session: "s"))
        model.edit(true)
        model.draft = "保留输入"
        model.receive(ServerEvent(type: "task", state: "running", text: String(repeating: "Details", count: 30), task: "D7"))
        model.receive(ServerEvent(type: "task", state: "completed", text: "result", task: "D7"))
        XCTAssertNotNil(model.taskNotice)
        XCTAssertEqual(model.draft, "保留输入")
        XCTAssertTrue(model.editing)
        for page in [nil, .controls] as [SessionModel.Page?] {
            model.page = page
            let view = FloatingBar(model: model) {}
            XCTAssertEqual(NSHostingView(rootView: view).fittingSize, PanelLayout.size(page: page, notice: true))
        }
    }
}
