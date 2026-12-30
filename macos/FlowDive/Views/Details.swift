import SwiftUI

struct Details: View {
    @ObservedObject var model: SessionModel
    let page: SessionModel.Page

    var body: some View {
        VStack(spacing: 10) {
            HStack(spacing: 10) {
                if case .result = page {
                    Button { model.page = .tasks } label: { Image(systemName: "chevron.left") }
                        .buttonStyle(RoundControl(filled: true, diameter: 28))
                        .accessibilityLabel(localized("返回任务列表", "Back to tasks"))
                }
                Text(title).font(.system(size: 18, weight: .semibold))
                if case .result(let id) = page {
                    Text(id).font(.subheadline.monospacedDigit()).foregroundStyle(.secondary)
                }
                Spacer()
                Button { model.page = nil } label: {
                    Image(systemName: "xmark").font(.system(size: 12, weight: .semibold))
                }
                .buttonStyle(RoundControl(filled: true, diameter: 28))
                .accessibilityLabel(localized("收起", "Close"))
            }
            ScrollView {
                content
            }
            .scrollBounceBehavior(.basedOnSize)
            .frame(maxHeight: .infinity, alignment: .top)
        }
    }

    private var content: some View {
        VStack(alignment: .leading, spacing: 12) {
            switch page {
            case .controls: controls
            case .history: history
            case .tasks: tasks
            case let .result(id):
                if let card = model.cards.first(where: { $0.id == id }) {
                    Text(card.text).lineSpacing(4).textSelection(.enabled)
                    if card.state == "completed" {
                        Button { model.revealTask(id) } label: {
                            Label(localized("在访达中显示任务文件", "Show task files in Finder"),
                                  systemImage: "folder").foregroundStyle(Color.panelBlue)
                        }
                    }
                }
            case .answer: Text(model.status).lineSpacing(4).textSelection(.enabled)
            case .resume:
                Text(model.status)
                Text(localized("继续操作时，本会话保留的相关文字和截图将发送给百炼。请核对共享屏幕。", "Continuing sends relevant saved text and screenshots to DashScope. Check the shared display."))
                    .foregroundStyle(.secondary)
                Button(localized("同意并继续", "Allow and continue"), action: model.resumeHistory)
                    .buttonStyle(.borderedProminent)
            }
        }
        .font(.system(size: 14))
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var title: String {
        switch page {
        case .controls: return localized("共享与权限", "Sharing & permissions")
        case .tasks: return localized("后台任务", "Background tasks")
        case .history: return localized("历史会话", "History")
        case .answer: return localized("回复", "Reply")
        case .result: return localized("任务详情", "Task details")
        case .resume: return localized("查看上次进度", "Review prior progress")
        }
    }

    @ViewBuilder private var controls: some View {
        Text(localized("任务指令、相关历史和共享屏幕截图会发送给百炼。开启语音播报后，回复文字也会发送给百炼。", "DashScope receives instructions, relevant history and shared screenshots. Reading replies aloud also sends the reply text."))
            .font(.system(size: 13)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        ForEach(NSScreen.screens, id: \.displayID) { screen in
            let shared = model.display == screen.displayID
            Button { model.share(shared ? nil : screen.displayID) } label: {
                HStack {
                    Image(systemName: "display").foregroundStyle(Color.panelBlue)
                    Text(screen.localizedName)
                    Spacer()
                    Text(shared ? localized("停止共享", "Stop sharing") : localized("共享", "Share"))
                        .foregroundStyle(shared ? Color.panelGreen : Color.panelBlue)
                }
                .padding(.horizontal, 13).frame(minHeight: 44)
                .background(shared ? Color.panelGreen.opacity(0.11) : Color.primary.opacity(0.065),
                            in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                .contentShape(Rectangle())
            }
            .disabled(!model.ready)
        }
        Divider()
        recognitionPicker
        speechToggle
        VStack(alignment: .leading, spacing: 5) {
            HStack {
                let label = localized("助手模型", "Assistant model")
                Text(label)
                Spacer()
                Picker(label, selection: Binding(get: { model.agentModel }, set: model.selectModel)) {
                    ForEach(AgentModel.allCases, id: \.self) { choice in
                        Text(choice.title).tag(choice)
                    }
                }
                .labelsHidden().pickerStyle(.menu).frame(width: 218)
            }
            Text(localized("从下一条指令起，前台操作和后台任务共用此模型。", "Applies to foreground and background tasks from your next instruction."))
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        Toggle(isOn: Binding(get: { model.slowReview }, set: model.setSlowReview)) {
            Text(localized("额外复核（Slow）", "Extra review (Slow)"))
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .toggleStyle(.switch).controlSize(.small)
        .help(localized("从下一条指令起额外调用模型核对结果，耗时更长。", "Adds a model check from the next instruction and takes longer."))
        Divider()
        VStack(alignment: .leading, spacing: 5) {
            Toggle(isOn: Binding(get: { model.background }, set: model.allowBackground)) {
                Text(localized("允许后台委派和历史压缩", "Allow background tasks and compaction"))
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .toggleStyle(.switch).controlSize(.small).disabled(model.display == nil || model.reviewing)
            Text(localized(
                "委派任务可直接运行命令、联网和读写本机文件，无需逐步确认。会话、截图和工具结果可能发送给模型。历史压缩只读。",
                "Delegates can run commands, use the network and read or write local files without further approval. Session text, screenshots and tool output may reach the model. Compaction is read-only."
            ))
            .font(.caption).foregroundStyle(.secondary)
            .fixedSize(horizontal: false, vertical: true)
        }
        Divider()
        InputAccessRow()
    }

    private var speechToggle: some View {
        let warning = localized("外放可能产生回声，建议戴耳机。", "Speakers can cause echo. Headphones are recommended.")
        return VStack(alignment: .leading, spacing: 5) {
            Toggle(isOn: Binding(get: { model.speechEnabled }, set: model.setSpeechEnabled)) {
                Text(localized("语音播报", "Read replies aloud"))
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            .toggleStyle(.switch).controlSize(.small)
            .accessibilityHint(warning)
            Label(warning, systemImage: "headphones")
                .font(.system(size: 12))
                .foregroundStyle(Color.panelBlue)
                .fixedSize(horizontal: false, vertical: true)
            if let error = model.playbackError {
                Text(error).font(.caption).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var recognitionPicker: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(localized("语音识别", "Speech recognition"))
                Spacer()
                Picker(localized("语音识别", "Speech recognition"),
                       selection: Binding(get: { model.recognition }, set: model.selectRecognition)) {
                    Text(localized("本地", "Local")).tag(Recognition.local)
                    Text(localized("百炼", "DashScope")).tag(Recognition.bailian)
                }
                .labelsHidden().pickerStyle(.segmented).frame(width: 218)
                .disabled(model.recognizing)
            }
            Text(model.recognition == .local
                 ? localized("麦克风音频仅在本机处理。", "Microphone audio stays on this Mac.")
                 : localized("开启麦克风时，音频实时发送给百炼。", "While listening, microphone audio streams to DashScope."))
                .font(.caption).foregroundStyle(.secondary)
            if model.recognizing {
                Text(localized("本句结束后可切换", "Switch after this utterance."))
                    .font(.caption).foregroundStyle(Color.panelBlue)
            }
            if let error = model.recognitionError {
                Text(error).font(.caption).textSelection(.enabled)
                    .foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    @ViewBuilder private var history: some View {
        if model.history.isEmpty { empty(localized("暂无历史会话", "No sessions yet")) }
        else {
            Text(localized("打开其他会话会结束当前会话并停止其后台任务。", "Opening another session stops the current session and its tasks."))
                .font(.caption).foregroundStyle(.secondary)
            ForEach(model.history) { item in
                Button { model.select(session: item.session) } label: {
                    HStack {
                        Image(systemName: "clock.arrow.circlepath").foregroundStyle(.secondary)
                            .frame(width: 32)
                        VStack(alignment: .leading, spacing: 3) {
                            Text(item.title).lineLimit(1)
                            Text(item.updated).foregroundStyle(.secondary).font(.caption)
                        }
                        Spacer()
                        Image(systemName: "chevron.right").foregroundStyle(.secondary)
                    }.frame(minHeight: 40).contentShape(Rectangle())
                }
                Divider()
            }
        }
    }

    @ViewBuilder private var tasks: some View {
        if model.cards.isEmpty {
            empty(localized("还没有后台任务", "No tasks yet"))
        } else {
            VStack(spacing: 0) {
                ForEach(model.cards) { item in
                    HStack(spacing: 12) {
                        Button { model.page = .result(item.id) } label: {
                            HStack(spacing: 12) {
                                taskIcon(item)
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(item.text).fontWeight(.medium).lineLimit(1)
                                    Text("\(item.id) · \(stateName(item.state))")
                                        .font(.system(size: 12)).monospacedDigit().foregroundStyle(.secondary)
                                }
                            }
                            .frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
                            .contentShape(Rectangle())
                        }
                        if item.active {
                            Button(localized("取消", "Cancel")) { model.cancel(item.id) }
                                .buttonStyle(.bordered).buttonBorderShape(.capsule)
                                .disabled(item.state == "cancelling")
                                .accessibilityLabel(localized("取消任务", "Cancel task") + " " + item.id)
                        } else {
                            Button { model.page = .result(item.id) } label: {
                                Image(systemName: "chevron.right")
                                    .font(.system(size: 13, weight: .semibold)).foregroundStyle(.secondary)
                            }
                            .buttonStyle(RoundControl(diameter: 32))
                            .accessibilityLabel(localized("查看任务", "View task") + " " + item.id)
                        }
                    }
                    .frame(height: 70)
                    if item.id != model.cards.last?.id { Divider().padding(.leading, 50) }
                }
            }
        }
    }

    private func taskIcon(_ item: TaskCard) -> some View {
        let symbol: String
        let color: Color
        switch item.state {
        case "completed": (symbol, color) = ("checkmark", .panelGreen)
        case "cancelled", "cancelling": (symbol, color) = ("minus", .secondary)
        case "failed": (symbol, color) = ("exclamationmark", .orange)
        default: (symbol, color) = ("hourglass", .panelBlue)
        }
        return Image(systemName: symbol)
            .font(.system(size: 16, weight: .semibold))
            .foregroundStyle(color)
            .frame(width: 38, height: 38)
            .background(color.opacity(0.13), in: Circle())
            .accessibilityHidden(true)
    }

    private func empty(_ text: String) -> some View {
        VStack(spacing: 12) {
            Image(systemName: "tray").font(.system(size: 26))
            Text(text)
        }
        .foregroundStyle(.secondary)
        .frame(maxWidth: .infinity, minHeight: 196)
    }

    private func stateName(_ state: String) -> String {
        switch state {
        case "running": return localized("执行中", "Running")
        case "completed": return localized("已完成", "Completed")
        case "cancelled": return localized("已取消", "Cancelled")
        case "cancelling": return localized("取消中", "Cancelling")
        case "failed": return localized("未完成", "Failed")
        default: return state
        }
    }
}

private struct InputAccessRow: View {
    @State private var access = InputAccess.denied
    @State private var opened: Bool?

    var body: some View {
        HStack {
            Label(message, systemImage: "keyboard")
                .foregroundStyle(access == .granted ? Color.panelGreen : Color.primary)
            Spacer()
            Button(localized("打开系统设置", "Open Settings")) {
                opened = InputAccess.openSettings()
            }
            .buttonStyle(.bordered)
        }
        .task {
            // The floating panel never becomes active when the user returns from Settings.
            while !Task.isCancelled {
                let next = InputAccess.current
                if next != access {
                    access = next
                    opened = nil
                    FlowLog.info("accessibility.changed", ["state": next.rawValue])
                }
                do { try await Task.sleep(for: .seconds(1)) } catch { return }
            }
        }
    }

    private var message: String {
        if opened == false {
            return localized("请手动打开「隐私与安全性」→「辅助功能」", "Open Privacy & Security → Accessibility")
        }
        switch access {
        case .granted: return localized("模拟键鼠 · 已授权", "Mouse & keyboard · Allowed")
        case .limited: return localized("模拟键鼠 · 仅部分应用已授权", "Mouse & keyboard · Limited access")
        case .denied:
            return opened == true
                ? localized("请在「辅助功能」中允许 FlowDive", "Allow FlowDive under Accessibility")
                : localized("模拟键鼠 · 辅助功能未授权", "Mouse & keyboard · Access required")
        }
    }
}
