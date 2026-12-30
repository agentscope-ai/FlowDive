import SwiftUI
import XCTest
@testable import FlowDive

final class LayoutTests: XCTestCase {
    @MainActor
    func testFloatingBarMatchesAppKitFrameInBothMaterials() throws {
        let model = SessionModel()
        model.receive(ServerEvent(type: "ready", session: "demo", text: "正在打开采购表"))
        model.receive(ServerEvent(type: "task", state: "completed", text: "采购清单整理完成", task: "D1"))
        model.receive(ServerEvent(type: "task", state: "running", text: "汇总本周客户反馈", task: "D2"))
        model.receive(ServerEvent(type: "task", state: "running", text: "对比三家供应商的报价", task: "D3"))
        let preview = ProcessInfo.processInfo.environment["FLOWDIVE_TEST_PREVIEW"]
        for material in [PanelMaterial.automatic, .frosted] {
            for page in [nil, .controls, .tasks, .result("D3"), .history, .answer, .resume] as [SessionModel.Page?] {
                model.page = page
                let view = FloatingBar(model: model, material: material) {}
                let size = PanelLayout.size(page: page)
                let host = NSHostingView(rootView: view)
                XCTAssertEqual(host.fittingSize, size)
                if let preview, material == .automatic, page == nil || page == .tasks || page == .controls {
                    host.frame = NSRect(origin: .zero, size: size)
                    host.layoutSubtreeIfNeeded()
                    let image = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
                    host.cacheDisplay(in: host.bounds, to: image)
                    let file = URL(fileURLWithPath: preview).appendingPathComponent("bar-\(Int(size.height)).png")
                    let data = image.representation(using: .png, properties: [:])
                    try XCTUnwrap(data).write(to: file)
                }
            }
        }
    }

    @MainActor
    func testCompactStatesKeepTheSameFootprint() {
        let model = SessionModel()
        model.receive(ServerEvent(type: "ready", session: "test", text: String(repeating: "test ", count: 30)))
        for index in 1...10 {
            model.receive(ServerEvent(type: "task", state: "running", text: "Test", task: "D\(index)"))
        }
        for state in ["idle", "stopped", "hold", "editing"] {
            switch state {
            case "stopped": model.stop()
            case "hold": model.stop(takeover: true)
            case "editing": model.edit(true)
            default: break
            }
            for scheme in [ColorScheme.light, .dark] {
                let view = FloatingBar(model: model) {}.environment(\.colorScheme, scheme)
                XCTAssertEqual(NSHostingView(rootView: view).fittingSize, PanelLayout.size(page: nil))
            }
        }
    }
}
