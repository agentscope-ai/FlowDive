import AppKit
import ApplicationServices
import ScreenCaptureKit

/// Only the newly created demo document can receive input. Never activate another window.
@MainActor
final class WordDocument: ObservableObject {
    let url: URL?
    var enabled: Bool { url != nil }
    @Published private(set) var image: CGImage?
    private var filter: SCContentFilter?
    private var pid: pid_t = 0
    private var moved = false
    private var typed = false
    private(set) var saved = false
    private var refresh: Task<Void, Never>?

    init() {
        url = ProcessInfo.processInfo.environment["FLOWDIVE_TEST_WORD_DOC"].map(URL.init(fileURLWithPath:))
    }

    private func value(_ object: AXUIElement, _ name: String) -> CFTypeRef? {
        var result: CFTypeRef?
        AXUIElementCopyAttributeValue(object, name as CFString, &result)
        return result
    }

    private func check() throws {
        guard let url, let app = NSRunningApplication(processIdentifier: pid),
              app.bundleIdentifier == "com.microsoft.Word", app.processIdentifier == pid,
              let raw = value(AXUIElementCreateApplication(pid), kAXFocusedWindowAttribute),
              CFGetTypeID(raw) == AXUIElementGetTypeID() else { throw DiveError("Word window unavailable") }
        let window = raw as! AXUIElement
        guard let doc = value(window, kAXDocumentAttribute) as? String,
              let file = URL(string: doc), file.isFileURL,
              file.resolvingSymlinksInPath().path == url.resolvingSymlinksInPath().path,
              !(value(window, kAXChildrenAttribute) as? [AXUIElement] ?? []).contains(where: { value($0, kAXRoleAttribute) as? String == "AXSheet" })
        else { throw DiveError("Word document identity changed") }
    }

    func start() async throws {
        guard let url, url.lastPathComponent.hasPrefix("FlowDive-Quotes-"),
              url.pathExtension == "docx", url.deletingLastPathComponent().lastPathComponent.hasPrefix("test."),
              let app = NSRunningApplication.runningApplications(withBundleIdentifier: "com.microsoft.Word").first
        else { throw DiveError("Use a new Word fixture") }
        pid = app.processIdentifier
        try check()
        let content = try await SCShareableContent.excludingDesktopWindows(true, onScreenWindowsOnly: true)
        let name = url.deletingPathExtension().lastPathComponent
        guard let window = content.windows.first(where: {
            $0.owningApplication?.processID == pid && $0.title?.hasPrefix(name) == true && $0.windowLayer == 0
        }) else { throw DiveError("Test window unavailable") }
        filter = SCContentFilter(desktopIndependentWindow: window)
        image = try await capture()
        refresh = Task { [weak self] in
            while !Task.isCancelled {
                do {
                    try await Task.sleep(for: .milliseconds(170))
                    self?.image = try await self?.capture()
                } catch { break }
            }
        }
    }

    func capture() async throws -> CGImage {
        try check()
        guard let filter else { throw DiveError("No Word window") }
        let config = SCStreamConfiguration()
        config.width = 1160
        config.height = Int((1160 * filter.contentRect.height / filter.contentRect.width).rounded())
        config.ignoreShadowsSingleWindow = true
        config.showsCursor = false
        let image = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
        try check()
        return image
    }

    func perform(_ action: DesktopAction) async throws {
        try check()
        func post(_ event: CGEvent) {
            event.setIntegerValueField(.eventSourceUserData, value: Input.marker)
            event.postToPid(pid)
        }
        switch (action.verb, action.text) {
        case ("key", "cmd+end") where !typed:
            try Input.key(KeyStroke("cmd+end"), post: post)
            moved = true
        case let ("type", text?) where moved && !typed:
            guard text.range(of: #"^[A-Za-z]+ \| Total \$[0-9]+ \| Savings \$[0-9]+$"#,
                             options: .regularExpression) != nil, text.count < 80 else {
                throw DiveError("Unexpected recommendation format")
            }
            try await Input.type(text, post: post, validate: check)
            typed = true
        case ("key", "cmd+s") where typed && !saved:
            try Input.key(KeyStroke("cmd+s"), post: post)
            saved = true
        default: throw DiveError("Unsupported Word action")
        }
    }
}
