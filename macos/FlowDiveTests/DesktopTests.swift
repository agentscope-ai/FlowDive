import AppKit
import XCTest
@testable import FlowDive

final class DesktopTests: XCTestCase {
    func testBrowserUsesFirstWindowFullyOnSharedDisplayOnlyWhenNeeded() {
        let shared = CGRect(x: 0, y: 0, width: 1728, height: 1117)
        let external = CGRect(x: -92, y: -992, width: 1920, height: 992)
        let split = CGRect(x: 0, y: -300, width: 1200, height: 650)
        let browser = CGRect(x: 0, y: 33, width: 1728, height: 999)
        let windows = [CGRect.null, external, split, browser, browser]
        XCTAssertEqual(BrowserWindow.candidate(on: shared, current: external, windows: windows), 3)
        XCTAssertNil(BrowserWindow.candidate(on: shared, current: browser, windows: windows))
        XCTAssertNil(BrowserWindow.candidate(on: shared, current: external, windows: [external, split]))
    }

    func testDispatchRequiresMatchingTurnFrameAndFreshID() {
        var gate = DispatchGate()
        XCTAssertFalse(gate.accepts(nil))
        let turn = gate.start()
        gate.capture("request")
        XCTAssertTrue(gate.register(request: "request", frame: "first"))
        XCTAssertFalse(gate.consume(turn: "another", frame: "first", id: "a"))
        XCTAssertFalse(gate.consume(turn: turn, frame: "stale", id: "a"))
        XCTAssertTrue(gate.consume(turn: turn, frame: "first", id: "a"))
        XCTAssertFalse(gate.consume(turn: turn, frame: "first", id: "b"))

        gate.capture("second")
        XCTAssertTrue(gate.register(request: "second", frame: "latest"))
        XCTAssertFalse(gate.consume(turn: turn, frame: "latest", id: "a"))
        XCTAssertTrue(gate.consume(turn: turn, frame: "latest", id: "b"))
    }

    func testTakeoverAndOverlappingCaptures() {
        var gate = DispatchGate()
        let original = gate.start()
        gate.capture("old")
        gate.capture("new")
        XCTAssertFalse(gate.register(request: "old", frame: "x"))
        XCTAssertTrue(gate.register(request: "new", frame: "y"))
        gate.stop()
        XCTAssertFalse(gate.consume(turn: original, frame: "y", id: "a"))
        XCTAssertFalse(gate.register(request: "new", frame: "z"))
        XCTAssertNotEqual(gate.start(), original)
        XCTAssertFalse(gate.accepts(original))
    }

    func testCanvasUsesTopLeftOnOffsetRetinaScreen() throws {
        let bounds = CGRect(x: -2560, y: -200, width: 2560, height: 1440)
        let canvas = Canvas(bounds)
        XCTAssertEqual(canvas.width, 1280)
        XCTAssertEqual(canvas.height, 720)
        XCTAssertEqual(try canvas.point(0, 0), CGPoint(x: -2559, y: -199))
        XCTAssertEqual(try canvas.point(1279, 719), CGPoint(x: -1, y: 1239))
        XCTAssertThrowsError(try canvas.point(-1, 0))
        XCTAssertThrowsError(try canvas.point(1280, 0))
        XCTAssertThrowsError(try canvas.point(0, 720))
        XCTAssertThrowsError(try canvas.point(nil, 10))
    }

    func testPortraitCoordinatesStayInsideSharedDisplay() throws {
        let canvas = Canvas(CGRect(x: 1000, y: -500, width: 1324, height: 2160))
        XCTAssertEqual(canvas.height, 1280)
        XCTAssertEqual(canvas.width % 16, 0)
        XCTAssertTrue(canvas.bounds.contains(try canvas.point(canvas.width - 1, canvas.height - 1)))
    }

    func testCursorUsesSharedDisplayPixelsAndOmitsOtherScreens() throws {
        for bounds in [CGRect(x: -2560, y: -200, width: 2560, height: 1440),
                       CGRect(x: 1000, y: -500, width: 1324, height: 2160)] {
            let canvas = Canvas(bounds)
            for (x, y) in [(0, 0), (600, 591), (canvas.width - 1, canvas.height - 1)] {
                XCTAssertEqual(canvas.cursor(at: try canvas.point(x, y)), CursorPosition(x: x, y: y))
            }
            XCTAssertEqual(canvas.cursor(at: bounds.origin), CursorPosition(x: 0, y: 0))
            XCTAssertNil(canvas.cursor(at: CGPoint(x: bounds.maxX, y: bounds.midY)))
            XCTAssertNil(canvas.cursor(at: CGPoint(x: bounds.midX, y: bounds.maxY)))
            XCTAssertNil(canvas.cursor(at: CGPoint(x: bounds.minX - 1, y: bounds.midY)))
        }
    }

    @MainActor
    func testArrowIsInEncodedFrameOnlyAndUsesTopLeftCoordinates() async throws {
        _ = NSApplication.shared
        let ctx = try XCTUnwrap(CGContext(data: nil, width: 1280, height: 832, bitsPerComponent: 8,
                                         bytesPerRow: 1280 * 4, space: CGColorSpaceCreateDeviceRGB(),
                                         bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue |
                                             CGBitmapInfo.byteOrder32Little.rawValue))
        let bounds = CGRect(x: 0, y: 0, width: 1280, height: 832)
        ctx.setFillColor(gray: 1, alpha: 1)
        ctx.fill(bounds)
        let frame = ScreenFrame(display: 0, canvas: Canvas(bounds), focus: WindowFocus(),
                                image: try XCTUnwrap(ctx.makeImage()))
        let clean = try await frame.encode()
        var marked = frame
        marked.cursor = CursorPosition(x: 600, y: 591)
        let jpeg = try await marked.encode()
        let decoded = try XCTUnwrap(NSBitmapImageRep(data: try XCTUnwrap(Data(base64Encoded: jpeg)))?.cgImage)
        XCTAssertFalse(ScreenFrame.matches(frame.image, decoded, 600, 591))
        XCTAssertTrue(ScreenFrame.matches(frame.image, decoded, 600, 832 - 591))
        let repeated = try await marked.encode()
        let original = try await frame.encode()
        XCTAssertEqual(repeated, jpeg)
        XCTAssertEqual(original, clean)
    }

    func testKeysDoNotGuessUnknownModifiersOrFallbackToReturn() throws {
        let stroke = try KeyStroke("fn+ctrl+left")
        XCTAssertEqual(stroke.code, 123)
        XCTAssertEqual(stroke.flags, [.maskSecondaryFn, .maskControl])
        XCTAssertEqual(try KeyStroke("cmd+n").code, 45)
        for key in ["", "cmd++", "cmd+cmd+n", "invalid+return", "cmd+unknown"] {
            XCTAssertThrowsError(try KeyStroke(key))
        }
    }

    func testOpenTargetClassificationWithoutOpeningAnything() throws {
        XCTAssertEqual(try OpenTarget("TextEdit"), .application("TextEdit"))
        XCTAssertEqual(try OpenTarget("https://example.org/"), .web(URL(string: "https://example.org/")!))
        if case .file(let url) = try OpenTarget("~/Documents") {
            XCTAssertEqual(url.lastPathComponent, "Documents")
        } else { XCTFail("Expected a local path") }
        for input in ["file:///tmp/a", "ftp://example.org", "foo/bar", "../secret", "https://", "Text\nEdit"] {
            XCTAssertThrowsError(try OpenTarget(input))
        }
    }

    func testReceiptEncodesOneExplicitOutcome() throws {
        let cases: [(ActionOutcome, String)] = [(.notRun, "not_run"), (.sent, "sent"), (.unknown, "unknown")]
        for (outcome, expected) in cases {
            let receipt = ClientEvent(type: "receipt", turn: "turn", id: "action", text: "detail", outcome: outcome)
            let data = try JSONEncoder().encode(receipt)
            let body = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: String])
            XCTAssertEqual(body, ["type": "receipt", "turn": "turn", "id": "action", "text": "detail", "outcome": expected])
        }
    }

    func testDoubleClickDecodesCoordinatesAndButton() throws {
        let raw = #"{"type":"action","turn":"turn","frame":"frame","id":"action","action":{"verb":"click","x":833,"y":25,"button":"double"}}"#
        let message = try JSONDecoder().decode(ServerEvent.self, from: Data(raw.utf8))
        XCTAssertEqual(message.action?.button, "double")
        XCTAssertEqual(message.action?.x, 833)
    }

    func testKeyboardCommandsUseTheSameSingleUseFrameAsClicks() throws {
        var gate = DispatchGate()
        gate.start("turn")
        let commands = [("key", "return"), ("key", "cmd+v"), ("type", "FlowDive")]
        for (index, command) in commands.enumerated() {
            let (verb, text) = command
            let raw = #"""
            {"type":"action","turn":"turn","frame":"f\#(index)","id":"a\#(index)",
             "action":{"verb":"\#(verb)","text":"\#(text)"}}
            """#
            let event = try JSONDecoder().decode(ServerEvent.self, from: Data(raw.utf8))
            XCTAssertEqual(event.action?.verb, verb)
            XCTAssertEqual(event.action?.text, text)
            let turn = try XCTUnwrap(event.turn)
            let frame = try XCTUnwrap(event.frame)
            let id = try XCTUnwrap(event.id)
            gate.capture("request")
            XCTAssertTrue(gate.register(request: "request", frame: frame))
            XCTAssertTrue(gate.consume(turn: turn, frame: frame, id: id))
            XCTAssertFalse(gate.consume(turn: turn, frame: frame, id: id))
        }
    }

    func testLocalCropRejectsChangedButtonButIgnoresDistantChanges() throws {
        let ctx = try XCTUnwrap(CGContext(data: nil, width: 256, height: 128, bitsPerComponent: 8,
                                         bytesPerRow: 1024, space: CGColorSpaceCreateDeviceRGB(),
                                         bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue))
        ctx.setFillColor(gray: 0, alpha: 1)
        ctx.fill(CGRect(x: 0, y: 0, width: 256, height: 128))
        let original = try XCTUnwrap(ctx.makeImage())
        ctx.setFillColor(gray: 1, alpha: 1)
        ctx.fill(CGRect(x: 20, y: 52, width: 80, height: 24))
        let changed = try XCTUnwrap(ctx.makeImage())
        XCTAssertFalse(ScreenFrame.matches(original, changed, 64, 64))
        XCTAssertTrue(ScreenFrame.matches(original, changed, 185, 64))
        XCTAssertTrue(ScreenFrame.matches(original, changed, 0, 0))
    }
}

extension DesktopTests {
    func testSpeechOnlyAppendsNewSentences() {
        var progress = SpeechProgress()
        XCTAssertNil(progress.append(state: "type", text: "Do not speak this."))
        XCTAssertEqual(progress.append(state: "say", text: "首句。"), "首句。")
        XCTAssertEqual(progress.append(state: "say", text: "首句。"), "")
        XCTAssertNil(progress.append(state: "ask", text: "首句。问题？"))
        XCTAssertNil(progress.append(state: "say", text: "错误的前缀"))
        XCTAssertEqual(progress.append(state: "say", text: "首句。还有一句"), "还有一句")
        XCTAssertEqual(progress.append(state: "say", text: "首句。还有一句"), "")
        progress = SpeechProgress()
        XCTAssertEqual(progress.append(state: "ask", text: "重新开始？"), "重新开始？")
    }
}
