import AppKit
import XCTest
@testable import FlowDive

final class FloatingPanelTests: XCTestCase {
    func testRightDockKeepsItsAnchorAndHasSeparateReleaseThreshold() {
        let area = CGRect(x: -1440, y: -120, width: 1440, height: 900)
        let size = PanelLayout.size(page: nil)
        var placement = PanelPlacement()
        placement.drag(to: CGPoint(x: -size.width - 20, y: 200), in: area)
        let bar = placement.frame(in: area, size: size)
        let head = placement.frame(in: area, size: size, compact: true)
        XCTAssertTrue(placement.docked)
        XCTAssertEqual(head.width, PanelLayout.head)
        XCTAssertEqual(head.height, PanelLayout.head)
        XCTAssertEqual(head.maxX, bar.maxX)
        XCTAssertEqual(head.midY, bar.midY)
        placement.drag(to: CGPoint(x: -size.width - 28, y: 240), in: area)
        XCTAssertTrue(placement.docked)
        placement.drag(to: CGPoint(x: -size.width - 80, y: 240), in: area)
        XCTAssertFalse(placement.docked)
        XCTAssertEqual(placement.frame(in: area, size: size, compact: true).width, size.width)
    }

    func testDetailsAndNoticeFitWithoutOverwritingDraggedPosition() {
        let area = CGRect(x: 100, y: 130, width: 1280, height: 720)
        var placement = PanelPlacement()
        placement.drag(to: CGPoint(x: -600, y: 1600), in: area)
        let bar = placement.frame(in: area, size: PanelLayout.size(page: nil))
        XCTAssertEqual(bar.minX, area.minX)
        XCTAssertEqual(bar.maxY, area.maxY)
        let controls = placement.frame(in: area, size: PanelLayout.size(page: .controls, notice: true))
        XCTAssertTrue(area.contains(controls))
        XCTAssertEqual(placement.frame(in: area, size: PanelLayout.size(page: nil)), bar)
    }

    @MainActor
    func testWindowDragFoldHoverAndReturnWithoutClicking() async throws {
        let screen = try XCTUnwrap(NSScreen.screens.first).visibleFrame
        let model = SessionModel()
        model.receive(ServerEvent(type: "ready", session: "probe", text: "Ready"))
        let panel = FloatingPanel(model: model)
        defer { panel.endSession() }
        panel.position()
        // Deliver events only to this offscreen panel, never to the system pointer.
        func drag(dx: CGFloat, dy: CGFloat, x: CGFloat? = nil) throws {
            let from = CGPoint(x: panel.frame.minX + (x ?? panel.frame.width / 2), y: panel.frame.midY)
            let to = CGPoint(x: from.x + dx, y: from.y + dy)
            for (type, point) in [(NSEvent.EventType.leftMouseDown, from), (.leftMouseDragged, to), (.leftMouseUp, to)] {
                let event = try XCTUnwrap(NSEvent.mouseEvent(
                    with: type, location: panel.convertPoint(fromScreen: point), modifierFlags: [],
                    timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: panel.windowNumber,
                    context: nil, eventNumber: 1, clickCount: 1, pressure: 1))
                panel.sendEvent(event)
            }
        }
        let initial = panel.frame
        try drag(dx: -70, dy: 85)
        XCTAssertFalse(model.editing)
        let moved = initial.offsetBy(dx: -70, dy: 85)
        XCTAssertEqual(panel.frame, moved)
        panel.position(avoiding: moved.insetBy(dx: 20, dy: 20))
        XCTAssertFalse(panel.frame.intersects(moved))
        panel.position()
        XCTAssertEqual(panel.frame, moved)
        try drag(dx: screen.maxX - moved.maxX, dy: 0, x: moved.width - 32)
        XCTAssertNotEqual(model.state, "stopped")
        let docked = panel.frame
        try await Task.sleep(for: .milliseconds(850))
        XCTAssertEqual(panel.frame.width, PanelLayout.head)
        XCTAssertEqual(panel.frame.maxX, docked.maxX)
        panel.mouseEntered(with: NSEvent())
        XCTAssertEqual(panel.frame, docked)
        panel.mouseExited(with: NSEvent())
        panel.mouseEntered(with: NSEvent())
        try await Task.sleep(for: .milliseconds(450))
        XCTAssertEqual(panel.frame, docked)
        model.edit(true)
        panel.mouseExited(with: NSEvent())
        try await Task.sleep(for: .milliseconds(450))
        XCTAssertEqual(panel.frame, docked)
        model.edit(false)
        panel.mouseExited(with: NSEvent())
        try await Task.sleep(for: .milliseconds(850))
        XCTAssertEqual(panel.frame.width, PanelLayout.head)
        try drag(dx: -180, dy: 50)
        XCTAssertEqual(panel.frame, docked.offsetBy(dx: -180, dy: 50))
        XCTAssertFalse(model.editing)
    }
}
