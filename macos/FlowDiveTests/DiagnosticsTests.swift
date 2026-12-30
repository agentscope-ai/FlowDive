import Foundation
import XCTest
@testable import FlowDive

final class DiagnosticsTests: XCTestCase {
    func testLogMetadataAndRotation() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let writer = FlowLog.Writer(directory: folder.path, limit: 240)
        for index in 0..<6 {
            writer.write("debug", "voice.final", ["turn": "turn-9", "chars": index, "ok": true, "task": nil,
                                                 "text": "private", "token": "secret", "verb": "unsafe input"])
        }
        writer.queue.sync {}
        for name in ["mac.jsonl", "mac.jsonl.1"] {
            let file = folder.appendingPathComponent(name)
            let bytes = try Data(contentsOf: file)
            let row = try XCTUnwrap(JSONSerialization.jsonObject(with: bytes) as? [String: Any])
            XCTAssertEqual(row["turn"] as? String, "turn-9")
            XCTAssertEqual(row["component"] as? String, "mac")
            XCTAssertEqual(row["ok"] as? Bool, true)
            XCTAssertTrue(try XCTUnwrap(row["ts"] as? String).hasSuffix("Z"))
            XCTAssertNil(row["text"])
            XCTAssertNil(row["token"])
            XCTAssertNil(row["verb"])
            XCTAssertNil(row["task"])
            XCTAssertEqual((try FileManager.default.attributesOfItem(atPath: file.path)[.posixPermissions]) as? Int, 0o600)
        }
    }

    func testSilentInputAndRecovery() {
        var meter = InputMeter()
        meter.append(Data(count: 32_000))
        XCTAssertEqual(meter.packets, 1)
        meter.resetWindow()
        XCTAssertFalse(meter.silent)
        meter.append(Data(count: 64_000))
        XCTAssertTrue(meter.silent)
        meter.append(Data([0, 128, 0, 0]))
        XCTAssertEqual(meter.peak, 32768)
        XCTAssertFalse(meter.silent)
        XCTAssertEqual(meter.bytes, 64_004)
    }

    func testDisabledFieldsStayLazy() throws {
        guard ProcessInfo.processInfo.environment["FLOWDIVE_LOG_LEVEL"] == "off" else {
            throw XCTSkip("Run with FLOWDIVE_LOG_LEVEL=off")
        }
        func fields() -> [String: Any?] { XCTFail("Log was evaluated"); return [:] }
        FlowLog.debug("test", fields())
        FlowLog.info("test", fields())
        FlowLog.error("test", fields())
        FlowLog.flush()
    }
}
