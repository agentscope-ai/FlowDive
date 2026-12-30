import Foundation
import XCTest
@testable import FlowDive

final class ApplicationLookupTests: XCTestCase {
    private let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)

    override func tearDownWithError() throws {
        if FileManager.default.fileExists(atPath: root.path) { try FileManager.default.removeItem(at: root) }
    }

    private func app(_ file: String, name: String, display: String) throws -> URL {
        let url = root.appendingPathComponent(file + ".app", isDirectory: true)
        let contents = url.appendingPathComponent("Contents")
        try FileManager.default.createDirectory(at: contents, withIntermediateDirectories: true)
        let info = ["CFBundleIdentifier": "test." + UUID().uuidString, "CFBundlePackageType": "APPL",
                    "CFBundleName": name, "CFBundleDisplayName": display]
        let data = try PropertyListSerialization.data(fromPropertyList: info, format: .xml, options: 0)
        try data.write(to: contents.appendingPathComponent("Info.plist"))
        return url.resolvingSymlinksInPath()
    }

    func testBundleNamesFileNamesAndDisplayNamesUseOneExactMatch() throws {
        let word = try app("Microsoft Word", name: "Word", display: "Microsoft Word")
        let passwords = try app("Passwords", name: "Passwords", display: "密码")
        let music = try app("QQMusic", name: "QQMusic", display: "QQ音乐")
        let apps: Set = [word, passwords, music]
        for name in ["Word", "Microsoft Word", "microsoftword.app", "Ｗｏｒｄ"] {
            XCTAssertEqual(try ApplicationLookup.resolve(name, among: apps), word)
        }
        for name in ["QQ音乐", "QQ 音乐", "QQ音乐.app", "QQMusic", "qq music.app", "ＱＱ音乐"] {
            XCTAssertEqual(try ApplicationLookup.resolve(name, among: apps), music)
        }
        XCTAssertEqual(try ApplicationLookup.resolve("密码", among: apps), passwords)
        for name in ["QQ", "音乐", "QQ音乐助手", "Pass", "PPT"] {
            XCTAssertThrowsError(try ApplicationLookup.resolve(name, among: apps)) { error in
                XCTAssertEqual((error as? AppLookupError)?.reason, .appNotFound)
            }
        }
        XCTAssertThrowsError(try ApplicationLookup.resolve(".app", among: apps)) { error in
            XCTAssertFalse(error is AppLookupError)
        }
    }

    func testSameAppFoundThroughTwoPathsIsNotAmbiguous() throws {
        let first = try app("Writer", name: "Writer", display: "文稿")
        let link = root.appendingPathComponent("Linked.app", isDirectory: true)
        try FileManager.default.createSymbolicLink(at: link, withDestinationURL: first)
        XCTAssertEqual(try ApplicationLookup.resolve("Writer", among: [first, link]), first)
    }

    func testAmbiguityReportsNamesWithoutPaths() throws {
        let a = try app("Writer A", name: "Writer", display: "Writer A")
        let b = try app("Writer B", name: "Writer", display: "Writer B")
        XCTAssertThrowsError(try ApplicationLookup.resolve("writer", among: [b, a])) { error in
            guard let lookup = error as? AppLookupError else { return XCTFail("Unexpected lookup failure") }
            XCTAssertEqual(lookup.reason, .appAmbiguous)
            XCTAssertEqual(lookup.candidates, ["Writer A", "Writer B"])
            XCTAssertFalse(lookup.localizedDescription.contains(self.root.path))
        }
        XCTAssertEqual(try ApplicationLookup.resolve("Writer B", among: [a, b]), b)
    }

    func testOnlyFailedApplicationLookupAddsAReasonToTheReceipt() throws {
        for (candidates, expected) in [([], "app_not_found"), (["A", "B"], "app_ambiguous")] {
            let error = AppLookupError(candidates: candidates)
            let receipt = ClientEvent(type: "receipt", turn: "t", id: "a", text: error.localizedDescription,
                                      outcome: .notRun, reason: error.reason)
            let data = try JSONEncoder().encode(receipt)
            let body = try XCTUnwrap(JSONSerialization.jsonObject(with: data) as? [String: String])
            XCTAssertEqual(body["outcome"], "not_run")
            XCTAssertEqual(body["reason"], expected)
        }
    }
}
