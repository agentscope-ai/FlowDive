import SwiftUI

struct FloatingBar: View {
    @ObservedObject var model: SessionModel
    var material = PanelMaterial.automatic
    @ObservedObject var bar = BarPresentation()
    var resize: () -> Void
    @FocusState private var focused: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        surfaces
            .onChange(of: model.page) { _, _ in resize() }
            .onChange(of: model.editing) { _, _ in resize() }
            .onChange(of: model.taskNotice != nil) { _, _ in resize() }
            .onChange(of: model.display) { _, _ in resize() }
    }

    @ViewBuilder private var surfaces: some View {
        #if compiler(>=6.2)
        if #available(macOS 26, *), material == .automatic {
            GlassEffectContainer(spacing: 4) { layout }
        } else {
            layout
        }
        #else
        layout
        #endif
    }

    private var layout: some View {
        VStack(spacing: PanelLayout.gap) {
            if let page = model.page {
                Details(model: model, page: page)
                    .padding(.horizontal, 20)
                    .padding(.vertical, 16)
                    .frame(width: PanelLayout.width, height: PanelLayout.detailsHeight(for: page))
                    .panelSurface(RoundedRectangle(cornerRadius: 28, style: .continuous), material: material)
            }

            if let notice = model.taskNotice {
                HStack(spacing: 6) {
                    Image(systemName: "checkmark.circle.fill").foregroundStyle(Color.panelGreen)
                    Text(notice).lineLimit(1).truncationMode(.middle)
                }
                .font(.system(size: 13, weight: .medium))
                .padding(.horizontal, 12)
                .frame(height: PanelLayout.noticeHeight)
                .panelSurface(Capsule(), material: material)
                .frame(maxWidth: PanelLayout.width - 56, alignment: .trailing)
                .padding(.trailing, 56)
                .allowsHitTesting(false)
            }
            toolbar
        }
        .buttonStyle(.plain)
    }

    private var toolbar: some View {
        let compact = bar.mode == .compact
        let docked = bar.mode != .floating
        let shape = BarShape(width: compact ? PanelLayout.head : PanelLayout.width)
        return ZStack(alignment: .trailing) {
            HStack(spacing: 4) {
                microphone
                display
                separator
                if model.editing { editor } else { caption }
                separator
                tasks
                stop
            }
            .font(.system(size: 17, weight: .medium))
            .padding(.horizontal, 11)
            .padding(.trailing, docked ? 46 : 0)
            .frame(width: PanelLayout.width, height: PanelLayout.barHeight)
            .opacity(compact ? 0 : 1)
            .animation(reduceMotion ? nil : (compact ? .easeOut(duration: 0.09) : .easeIn(duration: 0.12).delay(0.13)),
                       value: compact)
            .allowsHitTesting(!compact)
            .accessibilityHidden(compact)
            if docked { head }
        }
        .clipShape(shape)
        .panelSurface(shape, material: material)
    }

    private var head: some View {
        let compact = bar.mode == .compact
        let label = localized("移入展开，向左拖出浮条", "Hover to expand, drag left to undock")
        return Button(action: bar.reveal) {
            Image(systemName: "bird.fill")
                .font(.system(size: compact ? 23 : 17, weight: .medium))
                .foregroundStyle(Color.panelBlue)
                .overlay(alignment: .topTrailing) {
                    if model.microphone || model.display != nil || model.cards.contains(where: \.active) {
                        Circle().fill(model.microphone ? .orange : .panelGreen)
                            .frame(width: 8, height: 8)
                            .overlay(Circle().stroke(.background, lineWidth: 1.5))
                            .offset(x: 4, y: -3)
                    }
                }
                .frame(width: PanelLayout.head, height: PanelLayout.head)
                .contentShape(Circle())
        }
        .accessibilityLabel(label)
        .accessibilityValue(model.status)
        .help(label)
    }

    private var separator: some View {
        Capsule().fill(.primary.opacity(0.15))
            .frame(width: 1, height: 21).accessibilityHidden(true)
    }

    private var microphone: some View {
        let label = model.microphone ? localized("关闭麦克风", "Mute microphone") : localized("开启麦克风", "Turn on microphone")
        return Button { model.listen(!model.microphone) } label: {
            Image(systemName: model.microphone ? "mic.fill" : "mic.slash")
                .contentTransition(.symbolEffect(.replace))
        }
        .buttonStyle(RoundControl(selected: model.microphone, filled: true))
        .disabled(!model.ready)
        .accessibilityLabel(label)
        .help(label)
    }

    private var display: some View {
        let label = localized("共享与权限", "Sharing & permissions")
        let displayName = model.display.flatMap(NSScreen.display)?.localizedName ?? model.subtitle
        return Button { toggle(.controls) } label: {
            Image(systemName: "display")
                .overlay(alignment: .topTrailing) {
                    if model.display != nil {
                        Circle().fill(.green).frame(width: 8, height: 8)
                            .overlay(Circle().stroke(.background, lineWidth: 1.5))
                            .offset(x: 4, y: -3)
                    }
                }
        }
        .buttonStyle(RoundControl(selected: model.page == .controls))
        .accessibilityLabel(label)
        .accessibilityValue(displayName)
        .help(label + " · " + displayName)
    }

    private var tasks: some View {
        let count = model.cards.filter(\.active).count
        let selected: Bool
        switch model.page {
        case .tasks, .result: selected = true
        default: selected = false
        }
        let title = localized("后台任务", "Background tasks")
        return Button { toggle(.tasks) } label: {
            Image(systemName: "square.stack.3d.up")
                .overlay(alignment: .topTrailing) {
                    if count > 0 {
                        Text("\(count)").font(.system(size: 10, weight: .bold, design: .rounded))
                            .monospacedDigit().foregroundStyle(.white).padding(.horizontal, 4)
                            .frame(minWidth: 16, minHeight: 16)
                            .background(Color(red: 0.08, green: 0.35, blue: 0.84), in: Capsule())
                            .fixedSize().offset(x: 9, y: -7)
                    }
                }
        }
        .buttonStyle(RoundControl(selected: selected))
        .accessibilityLabel(title)
        .accessibilityValue(localized("\(count) 项进行中", "\(count) running"))
        .help(title)
    }

    private var stop: some View {
        Button {
            model.edit(false)
            model.stop()
        } label: {
            Image(systemName: "stop.fill")
                .font(.system(size: 14, weight: .semibold))
        }
        .buttonStyle(RoundControl(prominent: true))
        .disabled(!model.ready)
        .accessibilityLabel(localized("停止操作和播报", "Stop actions and speech"))
        .help(localized("停止操作和播报 (Esc)", "Stop actions and speech (Esc)"))
    }

    @ViewBuilder private var editor: some View {
        TextField(localized("输入指令", "Enter an instruction"), text: $model.draft)
            .textFieldStyle(.plain)
            .font(.system(size: 15))
            .padding(.leading, 9)
            .focused($focused)
            .onAppear { focused = true }
            .onSubmit(model.submitDraft)
            .onExitCommand { model.edit(false); model.stop() }
        Button(action: model.submitDraft) {
            Image(systemName: "arrow.up.circle.fill")
                .font(.system(size: 24)).foregroundStyle(.tint)
                .frame(width: 34, height: 40).contentShape(Rectangle())
        }
        .disabled(model.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
        .accessibilityLabel(localized("提交", "Send"))
    }

    @ViewBuilder private var caption: some View {
        Button {
            if !model.ready && model.state == "error" { model.connect() }
            else { model.edit(true) }
        } label: {
            HStack(spacing: 8) {
                Image(systemName: symbol)
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(tint)
                    .symbolEffect(.variableColor.iterative, isActive: !reduceMotion && model.state == "listening")
                    .frame(width: 22)
                    .accessibilityHidden(true)
                Text(model.status)
                    .font(.system(size: 15, weight: .medium))
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
            }
            .padding(.horizontal, 5)
            .frame(maxWidth: .infinity, minHeight: 44)
            .contentShape(Rectangle())
        }
        .help(model.status + "\n" + localized("点击输入，拖到右侧收起", "Click to type, drag to the right edge to dock"))
        if model.state == "hold" {
            Button(localized("恢复", "Resume"), action: model.resume)
                .font(.system(size: 13, weight: .semibold))
                .buttonStyle(.borderedProminent)
                .buttonBorderShape(.capsule)
                .padding(.trailing, 3)
        }
    }

    private var symbol: String {
        switch model.state {
        case "done": return "checkmark.circle.fill"
        case "error": return model.ready ? "exclamationmark.circle.fill" : "arrow.clockwise"
        case "hold": return "pause.fill"
        case "stopped": return "pause.circle.fill"
        case "thinking", "connecting": return "sparkles"
        case "waiting": return "clock"
        case "ask": return "questionmark.bubble"
        case "say": return model.speechEnabled ? "waveform" : "text.bubble"
        case "listening": return "waveform"
        default: return "keyboard"
        }
    }

    private var tint: Color {
        switch model.state {
        case "done", "listening": return .panelGreen
        case "hold", "error": return .orange
        default: return .panelBlue
        }
    }

    private func toggle(_ page: SessionModel.Page) {
        model.edit(false)
        model.page = model.page == page ? nil : page
    }
}

/// The glass contracts around a fixed bird without moving the controls underneath it.
private struct BarShape: InsettableShape {
    var width: CGFloat
    var inset: CGFloat = 0

    var animatableData: CGFloat {
        get { width }
        set { width = newValue }
    }

    func path(in rect: CGRect) -> Path {
        let progress = (width - PanelLayout.head) / (PanelLayout.width - PanelLayout.head)
        let height = PanelLayout.head + (PanelLayout.barHeight - PanelLayout.head) * progress
        let bounds = CGRect(x: rect.maxX - width, y: rect.midY - height / 2, width: width, height: height)
        return Capsule().path(in: bounds.insetBy(dx: inset, dy: inset))
    }

    func inset(by amount: CGFloat) -> BarShape { BarShape(width: width, inset: inset + amount) }
}
