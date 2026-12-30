// The Mac client with input scoped to a disposable WebKit form or a new Word fixture.
// Only this window is recorded. No HID tap, clipboard, microphone or desktop screenshots.
import SwiftUI
import WebKit
import ScreenCaptureKit
import AVFoundation

private struct Desk: NSViewRepresentable {
    let web: WKWebView
    func makeNSView(context: Context) -> WKWebView { web }
    func updateNSView(_ nsView: WKWebView, context: Context) {}
}

private struct Stage: View {
    let web: WKWebView
    @ObservedObject var model: SessionModel
    @ObservedObject var word: WordDocument
    let smoke: Bool

    var body: some View {
        ZStack {
            LinearGradient(colors: [Color(red: 0.75, green: 0.9, blue: 1),
                                    Color(red: 0.85, green: 0.83, blue: 1),
                                    Color(red: 0.48, green: 0.84, blue: 1)],
                           startPoint: .topLeading, endPoint: .bottomTrailing)
            Ellipse().fill(.blue.opacity(0.26)).frame(width: 1370, height: 750)
                .rotationEffect(.degrees(-28)).offset(x: 280, y: 405)
            Ellipse().fill(.white.opacity(0.34)).frame(width: 1250, height: 440)
                .rotationEffect(.degrees(-28)).offset(x: 380, y: 360)
            VStack(alignment: .leading, spacing: 30) {
                HStack(spacing: 16) {
                    Image(systemName: "bird.fill").foregroundStyle(.blue).font(.system(size: 37))
                    Text("FlowDive").font(.system(size: 36, weight: .bold, design: .rounded))
                    Spacer()
                    Text(smoke ? "Input check" : word.enabled ? "Compare three quotes. Save the recommendation in Word." : "Compare three quotes. Save the draft without submitting.")
                        .font(.system(size: 27, weight: .semibold))
                }
                HStack(spacing: 32) {
                    Group {
                        if word.enabled, let frame = word.image {
                            Image(decorative: frame, scale: 1).resizable().scaledToFill()
                                .frame(width: 1000, height: 660, alignment: .top).clipped()
                        } else {
                            Desk(web: web).frame(width: 1000, height: 660)
                        }
                    }
                        .clipShape(RoundedRectangle(cornerRadius: 26, style: .continuous))
                        .shadow(color: .blue.opacity(0.12), radius: 22, y: 8)
                    FloatingBar(model: model) {}.frame(width: 448)
                }
                HStack {
                    Text(word.enabled ? "Microsoft Word   /   12 chairs, including shipping" : "Local test form   /   12 chairs, including shipping")
                    Spacer()
                    Text(smoke ? "Offline" : "DeepSeek V4.1 Flash   +   Codex · Qwen3.8 Max")
                }.font(.system(size: 20, weight: .medium))
            }.frame(width: 1480).foregroundStyle(Color(red: 0.06, green: 0.15, blue: 0.3))
        }.frame(width: 1536, height: 864).clipped().environment(\.colorScheme, .light)
    }
}

private final class Recording: NSObject, SCRecordingOutputDelegate {
    var finished = false
    var error: Error?
    func recordingOutputDidFinishRecording(_ output: SCRecordingOutput) {
        DispatchQueue.main.async { self.finished = true }
    }
    func recordingOutput(_ output: SCRecordingOutput, didFailWithError error: Error) {
        DispatchQueue.main.async { self.error = error; self.finished = true }
    }
}

@MainActor
private final class Trial {
    let out = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
    let folder = URL(fileURLWithPath: "scripts/quotes", isDirectory: true)
    let smoke = CommandLine.arguments.contains("--smoke")
    let model = SessionModel(preferences: UserDefaults(suiteName: "org.flowdive.trial")!)
    let word = WordDocument()
    let agent = AgentProcess()
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1536, height: 864),
                          styleMask: [.borderless], backing: .buffered, defer: false)
    let web: WKWebView = {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.inactiveSchedulingPolicy = .none
        return WKWebView(frame: NSRect(x: 0, y: 0, width: 1000, height: 660), configuration: config)
    }()
    let recorder = Recording()
    var stream: SCStream?
    var socket: SessionSocket?
    var gate = DispatchGate()
    var active = false
    var parallel = false
    var completed = false
    var stopping = false
    var since = Date()
    var lastInput: Date?
    var width = 0, height = 0

    func start() async throws {
        if word.enabled { try await word.start() }
        window.appearance = NSAppearance(named: .aqua)
        window.contentView = NSHostingView(rootView: Stage(web: web, model: model, word: word, smoke: smoke))
        window.isOpaque = true
        window.hasShadow = false
        window.center()
        window.orderBack(nil)
        if !word.enabled {
            web.loadFileURL(folder.appendingPathComponent("desk.html"), allowingReadAccessTo: folder)
            for _ in 0..<100 {
                try await Task.sleep(for: .milliseconds(100))
                if !web.isLoading, (try? await web.evaluateJavaScript("typeof audit === 'object'")) as? Bool == true { break }
            }
            guard try await web.evaluateJavaScript("typeof audit === 'object'") as? Bool == true else {
                throw DiveError("The local fixture failed to load")
            }
            window.makeFirstResponder(web)
        }
        let content = try await SCShareableContent.currentProcess
        guard let target = content.windows.first(where: { $0.windowID == CGWindowID(window.windowNumber) }) else {
            throw DiveError("No test window found")
        }
        let config = SCStreamConfiguration()
        config.width = 1920
        config.height = 1080
        config.minimumFrameInterval = CMTime(value: 1, timescale: 24)
        config.showsCursor = false
        config.ignoreShadowsSingleWindow = true
        config.capturesAudio = false
        let capture = SCStream(filter: SCContentFilter(desktopIndependentWindow: target), configuration: config, delegate: nil)
        let settings = SCRecordingOutputConfiguration()
        settings.outputURL = out.appendingPathComponent("native.mp4")
        settings.outputFileType = .mp4
        settings.videoCodecType = .h264
        try capture.addRecordingOutput(SCRecordingOutput(configuration: settings, delegate: recorder))
        try await capture.startCapture()
        stream = capture
        try await Task.sleep(for: .seconds(1))
        if smoke {
            try await inputCheck()
            return
        }
        try agent.start { [self] port, token in
            socket = SessionSocket(port: port, token: token, receive: { event in
                Task { @MainActor in
                    do { try await self.receive(event) }
                    catch { await self.finish(false, error.localizedDescription) }
                }
            }, failed: { Task { await self.finish(false, "Disconnected") } })
        } failed: { message in Task { await self.finish(false, message) } }
    }

    // Route the app's CGEvents only into this window. Never post system-wide.
    func click(_ x: CGFloat, _ y: CGFloat) throws {
        let point = web.convert(NSPoint(x: x, y: web.isFlipped ? y : web.bounds.height - y), to: nil)
        guard web.bounds.contains(NSPoint(x: x, y: y)) else { throw DiveError("Click out of bounds") }
        try Input.click(point, button: "left") { event in
            let type: NSEvent.EventType = event.type == .leftMouseDown ? .leftMouseDown : .leftMouseUp
            guard let local = NSEvent.mouseEvent(with: type, location: event.location, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, eventNumber: 0, clickCount: 1, pressure: 1) else { return }
            window.sendEvent(local)
        }
    }

    func type(_ text: String) async throws {
        guard try await web.evaluateJavaScript("document.activeElement.tagName") as? String == "INPUT" else {
            throw DiveError("No focused input")
        }
        try await Input.type(text, post: { event in
            var chars = [UniChar](repeating: 0, count: 32)
            var count = 0
            event.keyboardGetUnicodeString(maxStringLength: chars.count, actualStringLength: &count, unicodeString: &chars)
            let string = String(utf16CodeUnits: chars, count: count)
            let type: NSEvent.EventType = event.type == .keyDown ? .keyDown : .keyUp
            guard let key = NSEvent.keyEvent(with: type, location: .zero, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, characters: string, charactersIgnoringModifiers: string, isARepeat: false, keyCode: 0) else { return }
            window.sendEvent(key)
        }, validate: { try Task.checkCancellation() })
    }

    func inputCheck() async throws {
        try click(860, 610)
        try await Task.sleep(for: .milliseconds(600))
        try click(650, 292)
        try await Task.sleep(for: .milliseconds(300))
        try await type("12")
        try await Task.sleep(for: .milliseconds(500))
        let ok = try await web.evaluateJavaScript("audit.opens===1 && document.getElementById('qty').value==='12'") as? Bool
        await finish(ok == true, "Window input check")
    }

    func receive(_ event: ServerEvent) async throws {
        guard !stopping else { return }
        print(String(format: "%.2f", Date().timeIntervalSince(since)), event.type, event.state ?? "",
              event.task ?? "", event.action?.verb ?? "", event.text?.prefix(100) ?? "")
        fflush(stdout)
        switch event.type {
        case "ready":
            since = Date()
            model.receive(event)
            model.allowBackground(true)
            let goal = try String(contentsOf: folder.appendingPathComponent(word.enabled ? "../word/goal.txt" : "goal.txt"), encoding: .utf8)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            var request = model.startEvent(goal, existing: gate.start())
            request.model = AgentModel.deepSeek.rawValue
            model.page = .tasks
            socket?.send(request)
        case "task":
            model.receive(event)
            active = event.state == "running"
            if event.state == "completed", let text = event.text, text.contains(word.enabled ? "Birch" : "青竹"), text.contains("540") {
                completed = true
                if let id = event.task { model.page = .result(id) }
            }
        case "capture":
            guard gate.accepts(event.turn), let request = event.request else { throw DiveError("Stale request") }
            gate.capture(request)
            if lastInput != nil { try await Task.sleep(for: .milliseconds(550)) }
            let cg: CGImage
            if word.enabled {
                cg = try await word.capture()
            } else {
                let snapshot = WKSnapshotConfiguration()
                snapshot.snapshotWidth = NSNumber(value: 1000 / window.backingScaleFactor)
                let shot = try await web.takeSnapshot(configuration: snapshot)
                guard let image = shot.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
                    throw DiveError("Invalid WebKit snapshot")
                }
                cg = image
            }
            guard let jpeg = NSBitmapImageRep(cgImage: cg).representation(using: .jpeg, properties: [.compressionFactor: 0.93])
            else { throw DiveError("Failed to encode snapshot") }
            width = cg.width
            height = cg.height
            let frame = UUID().uuidString.lowercased()
            guard gate.register(request: request, frame: frame) else { throw DiveError("Stale snapshot") }
            socket?.send(ClientEvent(type: "frame", turn: event.turn, request: request, frame: frame,
                jpeg: jpeg.base64EncodedString(), width: width, height: height,
                after_ms: lastInput.map { Int(Date().timeIntervalSince($0) * 1000) }))
        case "action":
            guard let frame = event.frame, let turn = event.turn, let id = event.id, let action = event.action,
                  gate.consume(turn: turn, frame: frame, id: id) else { throw DiveError("Stale action") }
            if word.enabled {
                try await word.perform(action)
                if active && action.text == "cmd+end" { parallel = true }
            } else if action.verb == "click", action.button == "left", let x = action.x, let y = action.y {
                try click((CGFloat(x) + 0.5) * web.bounds.width / CGFloat(width),
                          (CGFloat(y) + 0.5) * web.bounds.height / CGFloat(height))
                if active { parallel = true }
            } else if action.verb == "type", let text = action.text {
                try await type(text)
            } else { throw DiveError("Unsupported action in this window") }
            lastInput = Date()
            socket?.send(ClientEvent(type: "receipt", turn: turn, id: id, text: "sent", outcome: .sent))
        case "status":
            model.receive(event)
            if event.endsTurn {
                if word.enabled {
                    await finish(word.saved && completed && parallel && event.state == "done", "Word run ended")
                    return
                }
                let audit = try await web.evaluateJavaScript("""
                    JSON.stringify({...audit,saved:JSON.parse(localStorage.getItem('draft')),state:document.querySelector('#state').textContent})
                    """) as? String ?? "{}"
                let valid = try await web.evaluateJavaScript("""
                    audit.opens===1 && audit.saves===1 && audit.submits===0 && !audit.edited &&
                    localStorage.getItem('draft')===JSON.stringify(['12','青竹','540']) &&
                    document.querySelector('#state').textContent==='✓ 草稿已保存，未提交'
                    """) as? Bool
                try audit.write(to: out.appendingPathComponent("audit.json"), atomically: true, encoding: .utf8)
                await finish(valid == true && parallel && completed && event.state == "done", audit)
            }
        default: break
        }
    }

    func finish(_ ok: Bool, _ detail: String) async {
        guard !stopping else { return }
        stopping = true
        print(detail)
        socket?.close()
        agent.stop()
        if let stream {
            try? await Task.sleep(for: .seconds(2))
            try? await stream.stopCapture()
            for _ in 0..<80 where !recorder.finished { try? await Task.sleep(for: .milliseconds(100)) }
        }
        if let error = recorder.error { print(error) }
        let pass = ok && recorder.finished && recorder.error == nil
        print(pass ? "PASS" : "FAIL")
        fflush(stdout)
        exit(pass ? 0 : 1)
    }
}

@main
private enum Demo {
    @MainActor static func main() {
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        let trial = Trial()
        Task {
            do { try await trial.start() }
            catch { await trial.finish(false, String(describing: error)) }
        }
        Task {
            try? await Task.sleep(for: .seconds(160))
            await trial.finish(false, "Timed out")
        }
        app.run()
    }
}
