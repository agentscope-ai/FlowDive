import Foundation

func localized(_ zh: String, _ en: String) -> String {
    ProcessInfo.processInfo.environment["FLOWDIVE_LANGUAGE"] == "en" ? en : zh
}

enum AgentModel: String, CaseIterable {
    case deepSeek = "deepseek-v4.1-flash-1214"
    case qwen4 = "qwen4-max"
    case qwen38 = "qwen3.8-max"

    var title: String {
        switch self {
        case .deepSeek: "DeepSeek V4.1 Flash · 1214"
        case .qwen4: "Qwen4 Max"
        case .qwen38: "Qwen3.8 Max"
        }
    }
}

struct DesktopAction: Decodable {
    let verb: String
    var text: String?
    var x, y, x2, y2: Int?
    var button, direction: String?
}

enum ActionOutcome: String, Codable {
    case notRun = "not_run", sent, unknown
}

enum ActionReason: String, Encodable {
    case appNotFound = "app_not_found"
    case appAmbiguous = "app_ambiguous"
    case targetChanged = "target_changed"
}

protocol RecoverableActionError: LocalizedError {
    var reason: ActionReason { get }
}

struct HistoryEntry: Decodable, Identifiable {
    let session, title, updated: String
    var id: String { session }
}

struct ServerEvent: Decodable {
    let type: String
    var session, turn, request, frame, id: String?
    var state, text, task: String?
    var sessions: [HistoryEntry]?
    var action: DesktopAction?
    var stream: String?

    var endsTurn: Bool {
        type == "status" && state != "thinking" && state != "waiting" && state != "say"
    }
}

struct CursorPosition: Encodable, Equatable {
    let x, y: Int
}

struct ClientEvent: Encodable {
    let type: String
    var session, turn, request, frame, id: String?
    var text, task: String?
    var background, slow: Bool?
    var outcome: ActionOutcome?
    var reason: ActionReason?
    var jpeg: String?
    var width, height, after_ms: Int?
    var cursor: CursorPosition?
    var model, stream: String?
}

/// A frame grants one dispatch. A duplicate action never consumes a newer frame.
struct DispatchGate {
    private(set) var turn: String?
    private var request: String?
    private var frame: String?
    private var dispatched = Set<String>()

    @discardableResult
    mutating func start(_ existing: String? = nil) -> String {
        let id = existing ?? UUID().uuidString.lowercased()
        self = DispatchGate(turn: id)
        return id
    }

    mutating func stop() { self = DispatchGate() }

    func accepts(_ id: String?) -> Bool { id != nil && id == turn }

    mutating func capture(_ id: String) {
        request = id
        frame = nil
    }

    mutating func register(request id: String, frame: String) -> Bool {
        guard turn != nil, request == id else { return false }
        self.frame = frame
        request = nil
        return true
    }

    mutating func consume(turn: String, frame: String, id: String) -> Bool {
        guard accepts(turn), self.frame == frame, dispatched.insert(id).inserted else { return false }
        self.frame = nil
        return true
    }
}

struct DiveError: LocalizedError {
    let errorDescription: String?
    init(_ description: String) { errorDescription = description }
}

/// Capture the question context before the UI switches to listening.
enum VoiceInput {
    case command, reply

    init(state: String, activeTurn: String?) {
        // Streaming speech can already display "ask" while the turn is still live.
        self = state == "ask" && activeTurn == nil ? .reply : .command
    }

    private static let fillers: Set<String> = [
        "嗯", "嗯嗯", "啊", "呃", "哦", "唉", "唔", "对",
        "um", "uh", "hmm", "hm", "ah", "oh", "yeah", "yep", "yes"
    ]

    private static func normalized(_ text: String) -> String {
        text.trimmingCharacters(in: .whitespacesAndNewlines.union(.punctuationCharacters)).lowercased()
    }

    func accepts(_ text: String) -> Bool {
        let word = Self.normalized(text)
        guard !word.isEmpty else { return false }
        if self == .reply { return true }
        // The Chinese/English recognizer sometimes transcribes music as one or two kana.
        let shortKana = word.count <= 2 && word.unicodeScalars.allSatisfy { (0x3040...0x30FF).contains($0.value) }
        return !shortKana && !Self.fillers.contains(word)
    }

    static func cancelsTask(_ text: String) -> Bool {
        ["停", "停下", "停一下", "停止", "停止操作", "取消", "取消操作", "stop", "cancel"].contains(normalized(text))
    }
}

/// A speculative utterance has no authority over the current desktop frame.
struct VoicePreview {
    let id = UUID().uuidString.lowercased()
    let input: VoiceInput
    let priorState: String
    let priorStatus: String
    var restoreAnswer = false
    var deferred: ServerEvent?
    var echo: PlaybackEcho?

    func isEcho(_ text: String) -> Bool {
        echo?.matches(text, answering: priorState == "ask") == true
    }

    // Actions use the paused executor so they still receive a receipt.
    mutating func hold(_ event: ServerEvent) -> Bool {
        switch event.type {
        case "speech": return true
        case "status":
            deferred = event
            return true
        default: return false
        }
    }
}

/// Previews and the final status carry cumulative text. Only speak the unseen suffix.
struct SpeechProgress {
    private var kind: String?
    private var prefix = ""

    mutating func append(state: String, text: String) -> String? {
        guard state == "say" || state == "ask", kind == nil || kind == state,
              !text.isEmpty, text.hasPrefix(prefix) else { return nil }
        let suffix = String(text.dropFirst(prefix.count))
        kind = state
        prefix = text
        return suffix
    }
}
