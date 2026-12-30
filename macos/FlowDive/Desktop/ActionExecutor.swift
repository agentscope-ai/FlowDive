import AppKit

/// The only path from a remote instruction to a local desktop event.
@MainActor
final class ActionExecutor {
    private var marker: NSPanel?
    private var monitor: Any?
    private var lastMotion = Date.distantPast
    private var paused = false
    private var pauseCount = 0

    var avoid: (CGRect) -> Void = { _ in }

    func setPaused(_ paused: Bool) {
        if paused && !self.paused { pauseCount += 1 }
        self.paused = paused
    }

    func watch(_ takeover: @escaping (Bool) -> Void) {
        guard monitor == nil else { return }
        monitor = NSEvent.addGlobalMonitorForEvents(
            matching: [.keyDown, .leftMouseDown, .rightMouseDown, .otherMouseDown, .leftMouseDragged,
                       .rightMouseDragged, .scrollWheel, .mouseMoved]
        ) { [weak self] event in
            guard event.cgEvent?.getIntegerValueField(.eventSourceUserData) != Input.marker else { return }
            if event.type == .mouseMoved {
                self?.lastMotion = Date()
            } else {
                takeover(event.type == .keyDown && event.keyCode == 53)
            }
        }
    }

    func stopWatching() {
        if let monitor { NSEvent.removeMonitor(monitor) }
        monitor = nil
        marker?.orderOut(nil)
        marker = nil
    }

    func execute(_ action: DesktopAction, on frame: ScreenFrame, expires: ContinuousClock.Instant,
                 onSend: () -> Void = {}) async throws -> String {
        func checkDeadline() throws {
            try Task.checkCancellation()
            guard ContinuousClock.now < expires else { throw DiveError("动作已过期，未执行") }
        }
        let pointer = ["click", "drag", "hover", "scroll"].contains(action.verb)
        while true {
            while paused || (pointer && Date().timeIntervalSince(lastMotion) < 0.15) {
                try checkDeadline()
                try await Task.sleep(for: .milliseconds(20))
            }
            try checkDeadline()
            guard pointer else { break }
            // A pause can begin and end while the target is being captured.
            let before = pauseCount
            let motion = lastMotion
            do { try await frame.verifyPixels(action) }
            catch where before != pauseCount { continue }
            if before != pauseCount { continue }
            guard lastMotion == motion else { throw DiveError("鼠标位置在变化，未执行") }
            break
        }
        try checkDeadline()
        guard NSScreen.display(frame.display) != nil, CGDisplayBounds(frame.display) == frame.canvas.bounds else {
            throw DiveError("共享屏幕已变化")
        }
        let current = WindowFocus()
        let keyboard = action.verb == "key" || action.verb == "type"
        // Keyboard validation below also checks the exact focused control.
        guard keyboard || frame.focus.sameWindow(as: current) else { throw DiveError("窗口已改变，未执行") }
        if action.verb == "open", let text = action.text {
            let target = try OpenTarget(text)
            let before = pauseCount
            return try await target.open(on: frame.canvas.bounds) {
                try checkDeadline()
                // Looking up bundle metadata yields to voice input and user takeover.
                if case .application = target {
                    guard before == pauseCount, !paused,
                          frame.focus.sameWindow(as: WindowFocus()),
                          NSScreen.display(frame.display) != nil,
                          CGDisplayBounds(frame.display) == frame.canvas.bounds else {
                        throw DiveError("打开目标前桌面状态已变化，未执行")
                    }
                }
                onSend()
            }
        }
        guard action.verb == "show" || InputAccess.allows(current.bundle) else {
            throw DiveError(localized("请在「共享与权限」中为当前应用开启辅助功能",
                                      "Open Sharing & Permissions to allow Accessibility for the current app"))
        }
        // A partially typed string or drag must never resume from an old cursor position.
        let started = pauseCount
        func checkProgress() throws {
            try Task.checkCancellation()
            guard pauseCount == started else {
                throw DiveError(localized("输入已中断，请核对屏幕", "Input interrupted. Check the screen."))
            }
        }
        // A single action may post many events. Only the first crosses the dispatch boundary.
        var sent = false
        func post(_ event: CGEvent) {
            event.setIntegerValueField(.eventSourceUserData, value: Input.marker)
            if !sent {
                sent = true
                onSend()
            }
            event.post(tap: .cghidEventTap)
        }
        if keyboard {
            guard let text = action.text, !text.isEmpty else { throw DiveError("没有输入内容") }
            try frame.focus.validateKeyboard(current, display: frame.canvas.bounds, typing: action.verb == "type")
            if action.verb == "key" {
                try Input.key(KeyStroke(text), post: post)
            } else {
                try await Input.type(text, post: post) {
                    try checkProgress()
                    try frame.focus.validateKeyboard(WindowFocus(), display: frame.canvas.bounds, typing: false)
                }
            }
        } else {
            let point = try frame.canvas.point(action.x, action.y)
            let end = action.verb == "drag" ? try frame.canvas.point(action.x2, action.y2) : point
            let region = CGRect(origin: NSScreen.appKitPoint(point), size: CGSize(width: 1, height: 1))
                .union(CGRect(origin: NSScreen.appKitPoint(end), size: CGSize(width: 1, height: 1)))
            avoid(region.insetBy(dx: -8, dy: -8))
            switch action.verb {
            case "show":
                onSend()
                indicate(NSScreen.appKitPoint(point))
                return "已标注"
            case "click":
                try Input.click(point, button: action.button, post: post)
            case "hover": try Input.hover(point, post: post)
            case "scroll": try Input.scroll(point, direction: action.direction, post: post)
            case "drag": try await Input.drag(from: point, to: end, post: post, validate: checkProgress)
            default: throw DiveError("未知桌面动作")
            }
        }
        return "已派发，请核对新画面"
    }

    private func indicate(_ point: CGPoint) {
        marker?.orderOut(nil)
        let panel = NSPanel(
            contentRect: CGRect(x: point.x - 20, y: point.y - 20, width: 40, height: 40),
            styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false
        )
        panel.level = .statusBar
        panel.isOpaque = false
        panel.isFloatingPanel = true
        panel.hidesOnDeactivate = false
        panel.backgroundColor = .clear
        panel.ignoresMouseEvents = true
        panel.contentView?.wantsLayer = true
        panel.contentView?.layer?.cornerRadius = 20
        panel.contentView?.layer?.borderColor = NSColor.systemOrange.cgColor
        panel.contentView?.layer?.borderWidth = 4
        panel.orderFrontRegardless()
        marker = panel
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak panel] in panel?.orderOut(nil) }
    }
}
