import CoreGraphics
import CoreMedia
import XCTest
@testable import FlowDive

final class DispatchBoundaryTests: XCTestCase {
    private let display = CGRect(x: -1440, y: -150, width: 1440, height: 900)
    private let field = CGRect(x: -960, y: -90, width: 480, height: 48)

    func testTextInputAcceptsStableRangeOrConsistentlyUnsupportedSelection() throws {
        try TextSelection.unsupported.validate(against: .unsupported)
        try TextSelection.range(12, 0).validate(against: .range(12, 0))
        try TextSelection.range(12, 3).validate(against: .range(12, 3))
    }

    func testTextInputRejectsMovementAndReadFailures() {
        let before = TextSelection.range(12, 0)
        for after in [TextSelection.range(13, 0), .range(12, 3), .unsupported, .unavailable] {
            XCTAssertThrowsError(try before.validate(against: after))
            XCTAssertThrowsError(try after.validate(against: before))
        }
        XCTAssertThrowsError(try TextSelection.unavailable.validate(against: .unavailable))
        XCTAssertThrowsError(try TextSelection.unsupported.validate(against: .unavailable))
    }

    func testKeyboardTargetMustStayOnSharedDisplay() {
        let window = CGRect(x: -1100, y: -120, width: 1000, height: 700)
        XCTAssertTrue(WindowFocus.containsInput(on: display, window: window, field: field))
        XCTAssertTrue(WindowFocus.containsInput(on: display, window: window.insetBy(dx: -40, dy: -10), field: field))
        XCTAssertFalse(WindowFocus.containsInput(on: display, window: nil, field: field))
        XCTAssertFalse(WindowFocus.containsInput(on: display, window: .zero, field: field))
        XCTAssertFalse(WindowFocus.containsInput(on: display, window: window, field: field.offsetBy(dx: 1440, dy: 0)))
        XCTAssertFalse(WindowFocus.containsInput(on: display, window: window, field: field.offsetBy(dx: 700, dy: 0)))
    }

    func testUnknownFieldBoundsRequireContainedWindow() {
        XCTAssertTrue(WindowFocus.containsInput(on: display, window: display, field: nil))
        let spanning = display.offsetBy(dx: 100, dy: 0)
        XCTAssertFalse(WindowFocus.containsInput(on: display, window: spanning, field: nil))
        XCTAssertFalse(WindowFocus.containsInput(on: display, window: spanning, field: .zero))
        XCTAssertTrue(WindowFocus.containsInput(on: display, window: spanning, field: field))
    }

    func testCaptureUsesSampleTimeAndFallsBackOnlyForUnusableTimestamps() {
        let sample = CMTime(value: 1200, timescale: 1000)
        let received = CMTime(value: 1500, timescale: 1000)
        XCTAssertEqual(ScreenFrame.captureTime(sample, received: received), sample)
        for timestamp in [CMTime.invalid, .zero, .indefinite, received + sample] {
            XCTAssertEqual(ScreenFrame.captureTime(timestamp, received: received), received)
        }
    }

    @MainActor
    func testInvalidInputNeverPosts() async {
        func unexpected(_ event: CGEvent) { XCTFail("Unexpected event \(event.type)") }
        XCTAssertThrowsError(try Input.click(.zero, button: "invalid", post: unexpected))
        XCTAssertThrowsError(try Input.scroll(.zero, direction: "invalid", post: unexpected))
        do {
            try await Input.type("hello", post: unexpected) { throw CancellationError() }
            XCTFail("Validation should abort typing")
        } catch {
            XCTAssertTrue(error is CancellationError)
        }
    }

    @MainActor
    func testInterruptedDragReleasesButtonAfterFirstPost() async {
        var events: [CGEventType] = []
        do {
            try await Input.drag(from: .zero, to: CGPoint(x: 10, y: 10), post: { events.append($0.type) }) {
                if !events.isEmpty { throw CancellationError() }
            }
            XCTFail("Interrupted drag completed")
        } catch {
            XCTAssertTrue(error is CancellationError)
        }
        XCTAssertEqual(events, [.leftMouseDown, .leftMouseUp])
    }
}
