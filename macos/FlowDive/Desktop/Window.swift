import AppKit
import ApplicationServices

private extension AXUIElement {
    func value(_ name: String) -> CFTypeRef? {
        var raw: CFTypeRef?
        guard AXUIElementCopyAttributeValue(self, name as CFString, &raw) == .success else { return nil }
        return raw
    }

    func element(_ name: String) -> AXUIElement? {
        guard let raw = value(name), CFGetTypeID(raw) == AXUIElementGetTypeID() else { return nil }
        return (raw as! AXUIElement)
    }

    func read<T>(_ key: String, _ type: AXValueType, into result: inout T) -> Bool {
        guard let raw = value(key), CFGetTypeID(raw) == AXValueGetTypeID() else { return false }
        return withUnsafeMutablePointer(to: &result) { AXValueGetValue(raw as! AXValue, type, $0) }
    }

    var bounds: CGRect? {
        var rect = CGRect.zero
        guard read(kAXPositionAttribute, .cgPoint, into: &rect.origin),
              read(kAXSizeAttribute, .cgSize, into: &rect.size) else { return nil }
        return rect
    }

    var textSelection: TextSelection {
        var raw: CFTypeRef?
        let status = AXUIElementCopyAttributeValue(self, kAXSelectedTextRangeAttribute as CFString, &raw)
        if status == .attributeUnsupported { return .unsupported }
        var range = CFRange()
        guard status == .success, let raw, CFGetTypeID(raw) == AXValueGetTypeID(),
              AXValueGetValue(raw as! AXValue, .cfRange, &range) else { return .unavailable }
        return .range(range.location, range.length)
    }
}

/// Some editors expose the focused document but no text range. A failed read is different.
enum TextSelection: Equatable {
    case range(Int, Int), unsupported, unavailable

    func validate(against current: Self) throws {
        guard self != .unavailable, current != .unavailable else {
            FlowLog.debug("keyboard.selection_unavailable")
            throw DiveError("暂时无法读取文字选区，未输入")
        }
        guard self == current else {
            FlowLog.debug("keyboard.selection_changed")
            throw DiveError("文字选区已改变，未输入")
        }
        if self == .unsupported { FlowLog.debug("keyboard.selection_unsupported") }
    }
}

/// Route links to an existing browser window without moving windows between displays.
enum BrowserWindow {
    static func candidate(on display: CGRect, current: CGRect, windows: [CGRect]) -> Int? {
        guard !display.intersects(current) else { return nil }
        return windows.firstIndex { !$0.isEmpty && display.contains($0) }
    }

    @MainActor
    static func preferSharedDisplay(_ display: CGRect, for url: URL) throws {
        guard NSScreen.screens.count > 1,
              let viewer = NSWorkspace.shared.urlForApplication(toOpen: url),
              let app = NSWorkspace.shared.runningApplications.first(where: { $0.bundleURL == viewer }),
              InputAccess.allows(app.bundleIdentifier ?? "") else { return }
        let owner = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(owner, 0.2)
        guard let main = owner.element(kAXMainWindowAttribute)?.bounds, !display.intersects(main) else { return }
        let windows = (owner.value(kAXWindowsAttribute) as? [AXUIElement] ?? []).filter {
            $0.value(kAXSubroleAttribute) as? String == kAXStandardWindowSubrole &&
            $0.value(kAXMinimizedAttribute) as? Bool == false
        }
        guard let index = candidate(on: display, current: main, windows: windows.map({ $0.bounds ?? .null })) else {
            throw DiveError(localized("共享屏幕上没有可用的浏览器窗口", "No browser window on the shared display"))
        }
        let window = windows[index]
        try Task.checkCancellation()
        guard AXUIElementPerformAction(window, kAXRaiseAction as CFString) == .success,
              AXUIElementSetAttributeValue(window, kAXMainAttribute as CFString, kCFBooleanTrue) == .success,
              let bounds = owner.element(kAXMainWindowAttribute)?.bounds, display.contains(bounds) else {
            throw DiveError(localized("无法切换到共享屏幕上的浏览器", "Could not select a browser window on the shared display"))
        }
        FlowLog.info("open.browser_selected")
    }
}

/// AX identity and geometry are used only to validate local input.
struct WindowFocus {
    private let pid: pid_t
    let bundle: String
    private let window, field: AXUIElement?
    private let rect, fieldRect: CGRect?
    private let selection: TextSelection
    private let secure: Bool

    @MainActor
    init() {
        // A floating panel can own keyboard focus above the foreground application.
        let focused = AXUIElementCreateSystemWide().element(kAXFocusedUIElementAttribute)
        var owner: pid_t = 0
        let hasOwner = focused.map { AXUIElementGetPid($0, &owner) == .success && owner > 0 } ?? false
        let front = hasOwner ? NSRunningApplication(processIdentifier: owner) : NSWorkspace.shared.frontmostApplication
        pid = hasOwner ? owner : front?.processIdentifier ?? 0
        bundle = front?.bundleIdentifier ?? ""
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.12)
        let allowed = InputAccess.allows(bundle)
        field = allowed && hasOwner ? focused : nil
        window = allowed ? field?.element(kAXWindowAttribute) ?? app.element(kAXFocusedWindowAttribute) : nil
        rect = window?.bounds
        fieldRect = field?.bounds
        selection = field?.textSelection ?? .unavailable
        secure = (field?.value(kAXSubroleAttribute) as? String) == kAXSecureTextFieldSubrole
    }

    func sameWindow(as other: WindowFocus) -> Bool {
        guard pid != 0, pid == other.pid, window == other.window else {
            FlowLog.debug("window.changed", ["process_changed": pid != other.pid, "window_changed": window != other.window])
            return false
        }
        return true
    }

    /// If a control has no geometry, the entire window must be on the shared display.
    static func containsInput(on display: CGRect, window: CGRect?, field: CGRect?) -> Bool {
        guard let window, !window.isEmpty, display.intersects(window) else { return false }
        guard let field, !field.isEmpty else { return display.contains(window) }
        return display.contains(field)
    }

    func validateKeyboard(_ current: WindowFocus, display: CGRect, typing: Bool) throws {
        guard pid != getpid(), sameWindow(as: current), window != nil, field != nil, field == current.field else {
            FlowLog.debug("keyboard.focus_rejected", ["self_focused": pid == getpid(),
                                                       "window_missing": window == nil || current.window == nil,
                                                       "field_missing": field == nil || current.field == nil,
                                                       "field_changed": field != current.field])
            throw DiveError("输入窗口或焦点已改变，未执行")
        }
        guard !secure && !current.secure else { throw DiveError("请自行输入密码") }
        guard Self.containsInput(on: display, window: rect, field: fieldRect),
              Self.containsInput(on: display, window: current.rect, field: current.fieldRect) else {
            FlowLog.debug("keyboard.off_display")
            throw DiveError("无法确认输入位置在共享屏幕内，未执行")
        }
        if typing { try selection.validate(against: current.selection) }
    }
}
