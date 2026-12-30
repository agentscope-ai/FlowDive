import AVFoundation
import Foundation

/// One local stream per listening period. Only its current utterance can submit a command.
@MainActor
final class SpeechController {
    var onInput: ((Bool) -> Void)?
    var onBegan: (() -> Void)?
    var onPartial: ((String) -> Void)?
    var onFinal: ((String) -> Void)?
    var onDiscard: (() -> Void)?
    var onUnconfirmed: ((String) -> Void)?
    var onError: ((String) -> Void)?

    private let audio = SpeechAudio()
    private let localInput: () async throws -> AsyncStream<MicrophoneBlock>
    private var local: LocalSpeech?
    var streamID: String? { local?.streamID }
    private(set) var busy = false

    init(localInput: (() async throws -> AsyncStream<MicrophoneBlock>)? = nil) {
        self.localInput = localInput ?? { [audio] in
            let allowed = await AVCaptureDevice.requestAccess(for: .audio)
            FlowLog.info("audio.permission", ["allowed": allowed])
            guard allowed else { throw SpeechError.permission }
            try Task.checkCancellation()
            return try audio.start()
        }
    }

    func start(_ transport: LocalSpeechTransport) {
        guard !busy else { return }
        stop()
        local = LocalSpeech(transport: transport)
        FlowLog.info("asr.start", ["stream": streamID])
    }

    func receive(_ event: ServerEvent) {
        guard let local, event.type == "asr", event.stream?.lowercased() == local.streamID else { return }
        switch event.state {
        case "ready":
            local.start(source: localInput, input: { [weak self] in self?.onInput?($0) },
                        failed: { [weak self, weak local] error in
                guard let self, let local, self.local === local else { return }
                fail(error)
            })
        case "started":
            guard !busy else { return }
            busy = true
            onBegan?()
        case "partial":
            if busy { onPartial?(event.text ?? "") }
        case "final", "discarded", "unconfirmed":
            guard busy else { return }
            busy = false
            if event.state == "final" { onFinal?(event.text ?? "") }
            else if event.state == "discarded" { onDiscard?() }
            else { onUnconfirmed?(event.text ?? "") }
        case "error":
            fail(event.text ?? localized("本地语音识别不可用", "Local speech recognition unavailable"))
        default: break
        }
    }

    private func fail(_ message: String) {
        stop()
        onError?(message)
    }

    func stop() {
        if let streamID { FlowLog.info("asr.stop", ["stream": streamID]) }
        local?.stop()
        local = nil
        busy = false
        audio.stop()
    }
}

enum SpeechError: Error {
    case permission, audio, stalled
    var message: String {
        switch self {
        case .permission: localized("请在系统设置中允许 FlowDive 使用麦克风", "Allow microphone access in System Settings")
        case .stalled: localized("语音输入中断，请重新开启麦克风", "Audio input stopped. Turn the microphone back on.")
        case .audio: localized("音频设备不可用", "Audio input unavailable")
        }
    }
}
