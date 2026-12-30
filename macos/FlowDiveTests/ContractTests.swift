import XCTest
@testable import FlowDive

final class ContractTests: XCTestCase {
    func testSharedWireExamples() throws {
        let root = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let fixture = root.appendingPathComponent("tests/fixtures/desktop.jsonl")
        let events = try String(contentsOf: fixture, encoding: .utf8).split(whereSeparator: \.isNewline)
            .map { try JSONDecoder().decode(ServerEvent.self, from: Data($0.utf8)) }
        XCTAssertEqual(events.map(\.type), ["ready", "capture", "action", "status", "task", "history"])
        XCTAssertEqual(events.first?.session, events.last?.sessions?.first?.session)
        XCTAssertEqual(events[1].turn, events[2].turn)
        XCTAssertEqual(events[2].action?.button, "left")
        XCTAssertEqual(events[4].task, "D7")
    }

    @MainActor
    func testLoopbackChildProcess() async throws {
        let env = ProcessInfo.processInfo.environment
        try XCTSkipUnless(env["FLOWDIVE_TEST_AGENT"] == "1", "Opt in with FLOWDIVE_TEST_AGENT=1 and FLOWDIVE_PYTHON")
        let home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let agent = AgentProcess()
        var socket: SessionSocket?
        defer {
            socket?.close()
            agent.stop()
            try? FileManager.default.removeItem(at: home)
        }

        let received = expectation(description: "Read empty local history")
        var testEnv = env
        testEnv["FLOWDIVE_HOME"] = home.path
        testEnv["FLOWDIVE_INFERENCE_URL"] = "http://127.0.0.1:1/v1"
        testEnv["DASHSCOPE_API_KEY"] = ""
        try agent.start(environment: testEnv) { port, token in
            socket = SessionSocket(port: port, token: token) { event in
                switch event.type {
                case "ready":
                    XCTAssertNotNil(event.session)
                    socket?.send(ClientEvent(type: "prefill", turn: "preview"))
                case "capture":
                    XCTAssertEqual(event.turn, "preview")
                    XCTAssertNotNil(event.request)
                    socket?.send(ClientEvent(type: "discard", turn: event.turn))
                    socket?.send(ClientEvent(type: "history"))
                case "history":
                    XCTAssertNotNil(event.sessions)
                    received.fulfill()
                default: XCTFail("Unexpected event \(event.type)")
                }
            } failed: {
                XCTFail("WebSocket disconnected")
                received.fulfill()
            }
        } failed: { message in
            XCTFail(message)
            received.fulfill()
        }
        await fulfillment(of: [received], timeout: 20)
    }
}
