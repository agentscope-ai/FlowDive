import AppKit
import XCTest
@testable import FlowDive

final class NativeLoopTests: XCTestCase {
    @MainActor
    func testTextOnlyInOffscreenEditor() async throws {
        var env = ProcessInfo.processInfo.environment
        guard let url = env["FLOWDIVE_TEST_MODEL"], url.hasPrefix("http://127.0.0.1:") else {
            throw XCTSkip("Run via make test with the local plugin fixture")
        }
        let editor = NSTextView(frame: NSRect(x: 0, y: 0, width: 320, height: 96))
        let home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let agent = AgentProcess()
        let finished = expectation(description: "Input observed by Fast")
        var socket: SessionSocket?
        var gate = DispatchGate()
        var captures = 0
        var writes = 0
        defer {
            socket?.close()
            agent.stop()
            try? FileManager.default.removeItem(at: home)
        }
        env["FLOWDIVE_HOME"] = home.path
        env["FLOWDIVE_INFERENCE_URL"] = url
        env["DASHSCOPE_API_KEY"] = "fake"
        try agent.start(environment: env) { port, token in
            socket = SessionSocket(port: port, token: token) { event in
                switch event.type {
                case "ready":
                    socket?.send(ClientEvent(type: "start", turn: gate.start(), text: "输入 FlowDive",
                                             model: AgentModel.deepSeek.rawValue))
                case "capture":
                    guard gate.accepts(event.turn), let request = event.request else { return }
                    captures += 1
                    XCTAssertEqual(writes, captures == 1 ? 0 : 1)
                    gate.capture(request)
                    let image = NSImage(size: editor.bounds.size, flipped: false) { bounds in
                        NSColor.white.setFill()
                        bounds.fill()
                        editor.string.draw(at: .zero, withAttributes: [.foregroundColor: NSColor.black])
                        return true
                    }
                    guard let data = image.tiffRepresentation,
                          let rep = NSBitmapImageRep(data: data),
                          let jpeg = rep.representation(using: .jpeg, properties: [:]) else {
                        XCTFail("Failed to render fixture")
                        return
                    }
                    let id = UUID().uuidString.lowercased()
                    XCTAssertTrue(gate.register(request: request, frame: id))
                    socket?.send(ClientEvent(type: "frame", turn: event.turn, request: request, frame: id,
                                             jpeg: jpeg.base64EncodedString(),
                                             width: rep.pixelsWide, height: rep.pixelsHigh,
                                             after_ms: captures == 1 ? nil : (captures - 1) * 250,
                                             cursor: CursorPosition(x: captures == 1 ? 10 : 20, y: 15)))
                case "action":
                    guard let turn = event.turn, let id = event.id, let frame = event.frame,
                          gate.consume(turn: turn, frame: frame, id: id),
                          event.action?.verb == "type", let text = event.action?.text else {
                        XCTFail("Unrecognized action")
                        return
                    }
                    // Never synthesize system input. This text view has no window.
                    editor.insertText(text, replacementRange: editor.selectedRange())
                    writes += 1
                    let receipt = ClientEvent(type: "receipt", turn: turn, id: id, text: "verified", outcome: .sent)
                    socket?.send(receipt)
                    socket?.send(receipt)
                case "status":
                    if event.state == "thinking" { return }
                    XCTAssertEqual(event.state, "done", event.text ?? "")
                    finished.fulfill()
                default:
                    XCTFail("Unexpected event \(event.type)")
                }
            } failed: { XCTFail("Disconnected"); finished.fulfill() }
        } failed: { message in XCTFail(message); finished.fulfill() }
        await fulfillment(of: [finished], timeout: 20)
        XCTAssertEqual(editor.string, "FlowDive")
        XCTAssertEqual(writes, 1)
        XCTAssertEqual(captures, 2)
    }
}
