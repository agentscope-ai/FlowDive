import AppKit
import CoreMedia

struct TaskCard: Identifiable {
    let id, state, text: String
    var active: Bool { !["completed", "cancelled", "failed"].contains(state) }
}

@MainActor
final class SessionModel: ObservableObject {
    enum Page: Equatable { case controls, history, resume, tasks, result(String), answer }
    @Published var page: Page?
    @Published var draft = ""
    @Published var editing = false
    @Published private(set) var ready = false
    @Published private(set) var microphone = false
    @Published private(set) var speechEnabled: Bool
    @Published private(set) var recognition: Recognition
    @Published private(set) var agentModel: AgentModel
    @Published private(set) var slowReview: Bool
    @Published private(set) var recognizing = false
    @Published private(set) var recognitionError: String?
    @Published private(set) var playbackError: String?
    @Published private(set) var taskNotice: String?
    @Published private(set) var display: CGDirectDisplayID?
    @Published private(set) var background = false
    @Published private(set) var status = ""
    @Published private(set) var state = "idle"
    @Published private(set) var cards: [TaskCard] = []
    @Published private(set) var history: [HistoryEntry] = []
    @Published private(set) var reviewing = false

    let executor = ActionExecutor()
    private static let modelKey = "foreground" // Keep the user's saved model choice.
    private let preferences: UserDefaults
    private let agent = AgentProcess()
    private var waitingFor: String?
    private var canResumeDelivery = false
    private var noticeTimer: Task<Void, Never>?
    private var socket: SessionSocket?
    private let speech: SpeechController
    private var gate = DispatchGate()
    private var spoken = SpeechProgress()
    private var current: ScreenFrame?
    private var lastInput: CMTime?
    private var work: Task<Void, Never>?
    private var voiceTurn: VoicePreview?
    private var previewWork: Task<Void, Never>?
    private var active: Bool { gate.turn != nil || voiceTurn != nil }
    private var session: String?
    private var opening = false
    var setEditing: (Bool) -> Void = { _ in }

    var subtitle: String {
        if !ready { return localized("本机服务", "Local service") }
        if microphone { return localized("正在聆听", "Listening") }
        if let display { return NSScreen.display(display)?.localizedName ?? localized("屏幕已断开", "Disconnected") }
        return localized("未共享屏幕", "No screen shared")
    }

    init(preferences: UserDefaults = .standard, speech controller: SpeechController? = nil) {
        self.preferences = preferences
        speech = controller ?? SpeechController()
        slowReview = preferences.bool(forKey: "slowReview")
        speechEnabled = preferences.bool(forKey: "speechEnabled")
        recognition = preferences.string(forKey: "recognition").flatMap(Recognition.init(rawValue:)) ?? .local
        agentModel = preferences.string(forKey: Self.modelKey).flatMap(AgentModel.init(rawValue:)) ?? .deepSeek
        speech.onBusy = { [weak self] in self?.recognizing = $0 }
        speech.onInput = { [weak self] silent in
            guard let self, microphone, !editing, !active, state == "listening" else { return }
            update("listening", silent
                   ? localized("未收到声音，请检查输入设备", "No sound. Check your input device.")
                   : localized("正在聆听…", "Listening…"))
        }
        speech.onBegan = { [weak self] in
            guard let self else { return }
            guard microphone, ready, !reviewing, display != nil, !editing else {
                FlowLog.debug("voice.ignored", ["ready": ready, "editing": editing, "review": reviewing,
                                                "shared": display != nil, "microphone": microphone])
                return
            }
            speech.setPlaybackPaused(true)
            executor.setPaused(true)
            previewWork?.cancel()
            let preview = VoicePreview(
                input: voiceTurn?.input ?? VoiceInput(state: state, activeTurn: gate.turn),
                priorState: voiceTurn?.priorState ?? state, priorStatus: voiceTurn?.priorStatus ?? status,
                restoreAnswer: voiceTurn?.restoreAnswer ?? (page == .answer), deferred: voiceTurn?.deferred,
                echo: voiceTurn?.echo ?? speech.echoReference
            )
            voiceTurn = preview
            if page == .answer { page = nil }
            FlowLog.info("voice.begin", ["session": session, "stream": speech.streamID,
                                         "turn": preview.id, "active": gate.turn])
            update("listening", localized("请说…", "Listening…"))
            socket?.send(ClientEvent(type: "prefill", turn: preview.id))
        }
        speech.onPartial = { [weak self] text in
            guard let self, voiceTurn != nil else { return }
            status = text
        }
        speech.onDiscard = { [weak self] in
            guard let self, let voiceTurn else { return }
            discard(voiceTurn)
        }
        speech.onFinal = { [weak self] text in
            guard let self else { return }
            let echo = voiceTurn?.isEcho(text) == true
            let accepted = !echo && voiceTurn?.input.accepts(text) == true
            FlowLog.info("voice.final", ["turn": voiceTurn?.id, "stream": speech.streamID, "chars": text.count,
                                         "echo": echo, "accepted": accepted, "filtered": voiceTurn != nil && !accepted])
            guard let voiceTurn else { return }
            if !accepted {
                discard(voiceTurn)
            } else if (gate.turn != nil || speech.playback.paused) && VoiceInput.cancelsTask(text) {
                stop()
            } else {
                submit(text, existing: voiceTurn.id)
            }
        }
        speech.onUnconfirmed = { [weak self] text in
            guard let self, let voiceTurn else { return }
            let echo = voiceTurn.isEcho(text)
            FlowLog.info("voice.unconfirmed", ["turn": voiceTurn.id, "chars": text.count, "echo": echo])
            if echo { discard(voiceTurn); return }
            stop()
            if !text.isEmpty, draft.isEmpty {
                draft = text
                update("hold", localized("识别未定稿，点击检查草稿", "Review the unfinished transcript"))
            } else {
                update("hold", localized("未收到定稿，请再说一次", "Please repeat that"))
            }
        }
        speech.onPlaybackError = { [weak self] error in self?.playbackError = error }
        speech.onError = { [weak self] error in
            guard let self else { return }
            if voiceTurn != nil { stop() }
            if speech.streamID == nil {
                microphone = false
                recognitionError = error
                if active || speech.playbackID != nil { return }
            }
            update("error", state == "say" || state == "ask" ? "\(status) · \(error)" : error)
        }
    }

    private func discard(_ preview: VoicePreview) {
        FlowLog.info("voice.discard", ["turn": preview.id, "active": gate.turn])
        socket?.send(ClientEvent(type: "discard", turn: preview.id))
        endPreview()
        // A completed answer can still be playing after the foreground turn has ended.
        if gate.turn != nil || preview.priorState == "done" || preview.priorState == "ask" {
            update(preview.priorState, preview.priorStatus)
            if preview.restoreAnswer && page == nil { page = .answer }
            if let pending = preview.deferred { receive(pending) }
        } else {
            update("listening", localized("正在聆听…", "Listening…"))
        }
        speech.setPlaybackPaused(false)
    }

    private func endPreview() {
        previewWork?.cancel()
        previewWork = nil
        voiceTurn = nil
        executor.setPaused(false)
    }

    func connect() {
        close()
        update("connecting", localized("正在连接…", "Connecting…"))
        do {
            try agent.start { [weak self] port, token in
                self?.socket = SessionSocket(
                    port: port, token: token,
                    receive: { [weak self] in self?.receive($0) },
                    failed: { [weak self] in self?.failed(localized("本机服务已断开", "Disconnected")) }
                )
            } failed: { [weak self] in self?.failed($0) }
        } catch {
            FlowLog.error("agent.launch_failed", ["code": (error as NSError).code])
            failed(error.localizedDescription)
        }
    }

    func close() {
        invalidate()
        executor.stopWatching()
        listen(false)
        socket?.close()
        socket = nil
        agent.stop()
        display = nil
        background = false
        ready = false
        reviewing = false
        opening = false
        session = nil
        history.removeAll()
        clearTasks()
        draft = ""
        page = nil
        edit(false)
    }

    func showHistory() {
        page = .history
        if ready { socket?.send(ClientEvent(type: "history")) }
    }

    func select(session id: String? = nil) {
        guard ready else { return }
        revoke()
        edit(false)
        draft = ""
        ready = false
        opening = id != nil
        session = nil
        clearTasks()
        page = nil
        socket?.send(ClientEvent(type: id == nil ? "new" : "open", session: id))
    }

    func resumeHistory() {
        reviewing = false
        page = nil
        if display == nil { page = .controls }
        update("idle", localized("输入指令继续", "Enter a new instruction"))
    }

    func revealTask(_ id: String) {
        guard let session, UUID(uuidString: session) != nil,
              id.first == "D", Int(id.dropFirst()) != nil else { return }
        if active { stop(takeover: true) }
        let home = ProcessInfo.processInfo.environment["FLOWDIVE_HOME"] ?? "~/.flowdive"
        let root = URL(fileURLWithPath: (home as NSString).expandingTildeInPath)
        let folder = root.appendingPathComponent("sessions").appendingPathComponent(session)
            .appendingPathComponent("tasks").appendingPathComponent(id)
        NSWorkspace.shared.activateFileViewerSelecting([folder])
    }

    func cancel(_ id: String) {
        socket?.send(ClientEvent(type: "cancel", task: id))
    }

    func share(_ id: CGDirectDisplayID?) {
        guard id != display else { return }
        if display != nil { revoke() }
        guard let id else { return }
        guard CGPreflightScreenCaptureAccess() || CGRequestScreenCaptureAccess() else {
            FlowLog.error("screen.permission_denied")
            update("error", localized("请授权屏幕录制并重启应用", "Allow Screen Recording and restart"))
            return
        }
        display = id
        FlowLog.info("screen.shared", ["display": id, "accessibility": AXIsProcessTrusted()])
        executor.watch { [weak self] escape in
            guard let self else { return }
            if escape { stop() }
            else if active { stop(takeover: true) }
            else { canResumeDelivery = false }
        }
        if reviewing {
            page = .resume
        } else {
            update("idle", localized("点击输入指令", "Click to type"))
            if !draft.isEmpty { edit(true) }
        }
    }

    func displaysChanged() {
        guard let display else { return }
        revoke()
        update("error", NSScreen.display(display) == nil ? "共享屏幕已断开，请重选" : "屏幕布局已改变，请重选")
        page = .controls
    }

    func allowBackground(_ enabled: Bool) {
        if !enabled && background {
            stop()
            socket?.send(ClientEvent(type: "revoke"))
        }
        FlowLog.info("background.consent", ["enabled": enabled])
        background = enabled
    }

    func selectRecognition(_ selected: Recognition) {
        guard !recognizing, selected != recognition else { return }
        preferences.set(selected.rawValue, forKey: "recognition")
        recognition = selected
        recognitionError = nil
        if microphone { startRecognizer() }
    }

    func selectModel(_ selected: AgentModel) {
        preferences.set(selected.rawValue, forKey: Self.modelKey)
        agentModel = selected
    }

    func setSlowReview(_ enabled: Bool) {
        preferences.set(enabled, forKey: "slowReview")
        slowReview = enabled
    }

    func setSpeechEnabled(_ enabled: Bool) {
        guard enabled != speechEnabled else { return }
        speechEnabled = enabled
        playbackError = nil
        preferences.set(enabled, forKey: "speechEnabled")
        FlowLog.info("tts.preference", ["enabled": enabled])
        if !enabled { speech.silence(reason: "disabled") }
    }

    private func startRecognizer() {
        recognitionError = nil
        if !active && state != "ask" && speech.playbackID == nil {
            update("listening", localized("正在连接语音…", "Connecting voice…"))
        }
        switch recognition {
        case .local:
            guard let socket else {
                microphone = false
                update("error", localized("本机服务已断开", "Local service disconnected"))
                return
            }
            speech.startLocal(socket)
        case .bailian:
            speech.startBailian()
        }
    }

    func listen(_ enabled: Bool) {
        if enabled {
            guard ready, display != nil else { page = .controls; return }
            guard !reviewing else { page = .resume; return }
            if editing { edit(false) }
            microphone = true
            startRecognizer()
        } else {
            microphone = false
            speech.stopListening()
            if let voiceTurn {
                if gate.turn != nil { stop() }
                else { discard(voiceTurn) }
            }
            if state == "listening" { update("idle", localized("点击输入指令", "Click to type")) }
        }
    }

    func edit(_ enabled: Bool) {
        if enabled {
            guard ready else { return }
            guard !reviewing else { page = .resume; return }
            if active { stop(takeover: true) }
            speech.silence()
            page = nil
        }
        editing = enabled
        setEditing(enabled)
    }

    func submitDraft() {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        guard display != nil else {
            edit(false)
            page = .controls
            return
        }
        edit(false)
        draft = ""
        submit(text)
    }

    func resume() {
        guard display != nil else { page = .controls; return }
        submit(localized("继续", "Continue"))
    }

    func stop(takeover: Bool = false) {
        FlowLog.info("turn.stop", ["turn": voiceTurn?.id ?? gate.turn, "active": gate.turn, "takeover": takeover])
        invalidate()
        socket?.send(ClientEvent(type: "stop"))
        update(takeover ? "hold" : "stopped", takeover ? localized("你已接管", "Paused") : localized("已停止", "Stopped"))
    }

    private func submit(_ text: String, existing: String? = nil) {
        guard ready, !reviewing, display != nil else { return }
        if text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { stop(); return }
        let event = startEvent(text, existing: existing)
        socket?.send(event)
    }

    func startEvent(_ text: String, existing: String? = nil) -> ClientEvent {
        invalidate()
        let turn = gate.start(existing)
        FlowLog.info("turn.submit", ["session": session, "turn": turn, "voice": existing != nil,
                                     "model": agentModel.rawValue, "background": background,
                                     "slow": slowReview, "chars": text.count])
        page = nil
        update("thinking", text)
        return ClientEvent(type: "start", turn: turn, text: text, background: background,
                           slow: slowReview, model: agentModel.rawValue)
    }

    private func invalidate(keepSpeech: Bool = false) {
        gate.stop()
        canResumeDelivery = false
        waitingFor = nil
        work?.cancel()
        work = nil
        current = nil
        lastInput = nil
        endPreview()
        spoken = SpeechProgress()
        if !keepSpeech {
            speech.silence()
            if page == .answer { page = nil }
        }
    }

    private func revoke() {
        FlowLog.info("screen.revoked", ["turn": gate.turn, "session": session])
        invalidate()
        executor.stopWatching()
        listen(false)
        background = false
        display = nil
        socket?.send(ClientEvent(type: "revoke"))
        update("idle", localized("共享已关闭", "Sharing stopped"))
    }

    private func failed(_ reason: String) {
        close()
        update("error", reason)
    }

    private func update(_ state: String, _ message: String) {
        FlowLog.debug("ui.status", ["previous": self.state, "state": state, "turn": voiceTurn?.id ?? gate.turn,
                                    "session": session, "chars": message.count])
        self.state = state
        status = message
    }

    private func clearTasks() {
        noticeTimer?.cancel()
        noticeTimer = nil
        taskNotice = nil
        cards.removeAll()
    }

    private func resumeDelivery(_ task: String) {
        guard canResumeDelivery, ready, background, display != nil, !reviewing, !active,
              !editing, draft.isEmpty, page == nil, speech.playbackID == nil else { return }
        canResumeDelivery = false
        let turn = gate.start()
        update("thinking", localized("查看后台结果", "Checking the result"))
        FlowLog.info("task.resume", ["turn": turn, "session": session, "task": task])
        socket?.send(ClientEvent(type: "resume", turn: turn, task: task))
    }

    private func updateTask(_ card: TaskCard) {
        guard let index = cards.firstIndex(where: { $0.id == card.id }) else {
            cards.insert(card, at: 0)
            return
        }
        let previous = cards[index]
        cards[index] = card
        guard previous.state == "running", card.state == "completed", waitingFor != card.id else { return }
        resumeDelivery(card.id)
        let title = previous.text.prefix(32)
        taskNotice = localized("\(card.id) · \(title)已完成", "\(card.id) · \(title) completed")
        noticeTimer?.cancel()
        noticeTimer = Task { [weak self] in
            do { try await Task.sleep(for: .seconds(2)) } catch { return }
            self?.taskNotice = nil
        }
    }

    func receive(_ event: ServerEvent) {
        if event.type == "status", gate.accepts(event.turn) {
            waitingFor = event.state == "waiting" ? event.task : nil
        }
        // The last foreground event may already be on the wire when speech begins.
        if gate.accepts(event.turn), voiceTurn?.hold(event) == true { return }
        switch event.type {
        case "asr":
            speech.receive(event)
        case "ready":
            invalidate()
            session = event.session
            ready = true
            reviewing = opening
            opening = false
            update("idle", event.text ?? localized("点击输入指令", "Click to type"))
            if reviewing { page = .resume }
            else if page == .history { showHistory() }
        case "history":
            history = event.sessions ?? []
        case "task":
            guard session != nil, event.session == nil || session == event.session,
                  let id = event.task, let state = event.state else { return }
            updateTask(TaskCard(id: id, state: state, text: event.text ?? ""))
        case "speech", "status":
            guard let state = event.state, gate.accepts(event.turn) else {
                FlowLog.debug("turn.stale", ["turn": event.turn, "active": gate.turn])
                return
            }
            let final = event.type == "status"
            if state == "say" || state == "ask" {
                guard let text = event.text, let suffix = spoken.append(state: state, text: text) else {
                    if final { stop() }
                    return
                }
                // Enabling playback mid-reply must not read a detached suffix.
                if speechEnabled, suffix == text || speech.playbackID != nil {
                    playbackError = nil
                    speech.speak(suffix, final: final, turn: event.turn)
                }
                if event.endsTurn { invalidate(keepSpeech: true) }
                else if final { spoken = SpeechProgress() }
                update(state, text)
                if final, text.count > 16, page == nil { page = .answer }
            } else if final {
                // A successful review closes the turn without replacing or replaying its answer.
                let keepAnswer = state == "done" && self.state == "say"
                if event.endsTurn { invalidate(keepSpeech: state == "done") }
                if !keepAnswer, page == .answer { page = nil }
                update(state, keepAnswer ? status : event.text ?? state)
                if state == "done" {
                    canResumeDelivery = true
                    if let task = event.task { resumeDelivery(task) }
                }
            }
        case "capture":
            guard let turn = event.turn, gate.accepts(turn) || voiceTurn?.id == turn,
                  let request = event.request, let display else { return }
            capture(turn: turn, request: request, display: display)
        case "action":
            guard let turn = event.turn, let id = event.id, let frame = current,
                  event.frame == frame.id, let action = event.action,
                  gate.consume(turn: turn, frame: frame.id, id: id) else { return }
            dispatch(action, turn: turn, frame: frame, id: id)
        default:
            break
        }
    }

    private func capture(turn: String, request: String, display: CGDirectDisplayID) {
        let preview = voiceTurn?.id == turn
        if preview {
            previewWork?.cancel()
        } else {
            work?.cancel()
            current = nil
            gate.capture(request)
        }
        let start = ContinuousClock.now
        let input = preview ? nil : lastInput
        FlowLog.debug("screen.capture", ["turn": turn, "request": request, "preview": preview])
        let capture = Task {
            do {
                let frame = try await ScreenFrame.capture(display: display, after: input)
                let captured = FlowLog.elapsed(start)
                let jpeg = try await frame.encode()
                FlowLog.debug("screen.encoded", ["turn": turn, "request": request, "frame": frame.id,
                                                 "width": frame.canvas.width, "height": frame.canvas.height,
                                                 "cursor_x": frame.cursor?.x, "cursor_y": frame.cursor?.y,
                                                 "base64_bytes": jpeg.utf8.count, "capture_ms": captured,
                                                 "after_ms": frame.afterMS,
                                                 "elapsed_ms": FlowLog.elapsed(start)])
                guard !Task.isCancelled else { return }
                if preview {
                    guard voiceTurn?.id == turn else { return }
                } else {
                    guard gate.accepts(turn), gate.register(request: request, frame: frame.id) else { return }
                    current = frame
                }
                socket?.send(ClientEvent(type: "frame", turn: turn, request: request, frame: frame.id,
                                         jpeg: jpeg, width: frame.canvas.width,
                                         height: frame.canvas.height, after_ms: frame.afterMS,
                                         cursor: frame.cursor))
            } catch {
                guard !Task.isCancelled, preview ? voiceTurn?.id == turn : gate.accepts(turn) else { return }
                FlowLog.error("screen.failed", ["turn": turn, "request": request, "preview": preview,
                                                "code": (error as NSError).code, "elapsed_ms": FlowLog.elapsed(start)])
                socket?.send(ClientEvent(type: "error", turn: turn, request: request, text: error.localizedDescription))
            }
        }
        if preview { previewWork = capture } else { work = capture }
    }

    private func dispatch(_ action: DesktopAction, turn: String, frame: ScreenFrame, id: String) {
        current = nil
        let start = ContinuousClock.now
        let expires = start.advanced(by: .seconds(22))
        work = Task { [socket] in
            var outcome = ActionOutcome.notRun
            var reason: ActionReason?
            let detail: String
            do {
                detail = try await executor.execute(action, on: frame, expires: expires) {
                    outcome = .unknown
                    FlowLog.info("action.start", ["turn": turn, "id": id, "frame": frame.id, "verb": action.verb])
                }
                outcome = .sent
            } catch {
                detail = error.localizedDescription
                if outcome == .notRun { reason = (error as? RecoverableActionError)?.reason }
            }
            if gate.accepts(turn), outcome != .notRun { lastInput = CMClock.hostTimeClock.time }
            // Even a cancelled turn can settle its own action on the original connection.
            FlowLog.info("action.receipt", ["turn": turn, "id": id, "outcome": outcome.rawValue,
                                            "reason": reason?.rawValue, "elapsed_ms": FlowLog.elapsed(start)])
            socket?.send(ClientEvent(type: "receipt", turn: turn, id: id, text: detail, outcome: outcome, reason: reason))
        }
    }
}
