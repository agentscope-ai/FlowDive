import SwiftUI
import AVFoundation

@main
@MainActor
final class FlowDiveApp: NSObject, NSApplicationDelegate, NSMenuDelegate {
    static func main() {
        let app = NSApplication.shared
        if CommandLine.arguments.dropFirst().first == "--test-echo" {
            Task { await EchoTest.run(CommandLine.arguments.last ?? "") }
            app.run()
            return
        }
        let host = FlowDiveApp()
        app.setActivationPolicy(.accessory)
        app.delegate = host
        withExtendedLifetime(host) { app.run() }
    }

    private let model = SessionModel()
    private let statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    private lazy var panel = FloatingPanel(model: model)

    func applicationDidFinishLaunching(_ notification: Notification) {
        FlowLog.info("app.launch", ["accessibility": AXIsProcessTrusted(),
                                   "screen": CGPreflightScreenCaptureAccess(),
                                   "model": model.agentModel.rawValue,
                                   "microphone": model.microphone,
                                   "mic_permission": AVCaptureDevice.authorizationStatus(for: .audio).rawValue,
                                   "speech_enabled": model.speechEnabled,
                                   "speech_configured": ProcessInfo.processInfo.environment["DASHSCOPE_API_KEY"]?.isEmpty == false])
        statusItem.button?.image = NSImage(systemSymbolName: "bird.fill", accessibilityDescription: "FlowDive")
        statusItem.button?.toolTip = "FlowDive"
        let menu = NSMenu()
        menu.delegate = self
        statusItem.menu = menu

        model.setEditing = { [weak panel] active in
            if active { panel?.makeKeyAndOrderFront(nil) }
            else if panel?.isKeyWindow == true {
                panel?.makeFirstResponder(nil)
                panel?.orderOut(nil)
                panel?.orderFrontRegardless()
            }
        }
        model.executor.avoid = { [weak panel] rect in panel?.position(avoiding: rect) }
        NotificationCenter.default.addObserver(self, selector: #selector(displaysChanged),
                                               name: NSApplication.didChangeScreenParametersNotification, object: nil)
        NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            guard event.keyCode == 53, let self, panel.isVisible else { return event }
            model.edit(false)
            model.stop()
            return nil
        }
        if CommandLine.arguments.contains("--permissions") { settings() }
    }

    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        func add(_ label: String, _ action: Selector, _ key: String = "") {
            let item = NSMenuItem(title: label, action: action, keyEquivalent: key)
            item.target = self
            menu.addItem(item)
        }
        if panel.isVisible {
            add(localized("结束会话", "End session"), #selector(end))
            if model.ready { add(localized("新建会话", "New session"), #selector(newSession)) }
        } else {
            add(localized("开始会话", "Start session"), #selector(startSession))
        }
        add(localized("历史会话", "History"), #selector(history))
        add(localized("共享与权限…", "Sharing & permissions…"), #selector(settings))
        menu.addItem(.separator())
        add(localized("退出 FlowDive", "Quit FlowDive"), #selector(quit), "q")
    }

    @objc private func startSession() {
        guard !panel.isVisible else { return }
        model.connect()
        if !UserDefaults.standard.bool(forKey: "controlsShown") {
            model.page = .controls
            UserDefaults.standard.set(true, forKey: "controlsShown")
        }
        panel.position()
        panel.orderFrontRegardless()
    }

    @objc private func newSession() { model.select() }

    @objc private func settings() {
        startSession()
        model.edit(false)
        model.page = .controls
        panel.position()
    }

    @objc private func history() {
        startSession()
        model.edit(false)
        model.showHistory()
    }

    @objc private func displaysChanged() {
        model.displaysChanged()
        if panel.isVisible { panel.position() }
    }

    @objc private func end() {
        panel.endSession()
        model.close()
    }

    @objc private func quit() { NSApp.terminate(nil) }
    func applicationWillTerminate(_ notification: Notification) {
        model.close()
        FlowLog.info("app.exit")
        FlowLog.flush()
    }
}
