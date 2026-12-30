import Foundation

/// Only pass operational metadata. Never pass payloads, credentials or localized errors.
enum FlowLog {
    private static let level = ProcessInfo.processInfo.environment["FLOWDIVE_LOG_LEVEL"]?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? "debug"
    static let debugging = level == "debug"
    private static let writer = Writer()

    static func debug(_ event: String, _ fields: @autoclosure () -> [String: Any?] = [:]) {
        if debugging { writer.write("debug", event, fields()) }
    }

    static func info(_ event: String, _ fields: @autoclosure () -> [String: Any?] = [:]) {
        if level != "off" { writer.write("info", event, fields()) }
    }

    static func error(_ event: String, _ fields: @autoclosure () -> [String: Any?] = [:]) {
        if level != "off" { writer.write("error", event, fields()) }
    }

    static func flush() {
        if level != "off" { writer.queue.sync {} }
    }

    static func elapsed(_ start: ContinuousClock.Instant) -> Int {
        let parts = (ContinuousClock.now - start).components
        return Int(parts.seconds * 1000 + parts.attoseconds / 1_000_000_000_000_000)
    }

    /// Serialize and rotate away from the main and audio threads.
    final class Writer {
        let queue = DispatchQueue(label: "ai.flowllm.FlowDive.log", qos: .utility)
        private let file: URL
        private let limit: UInt64
        private var output: FileHandle?
        private var size: UInt64 = 0
        private static let labels: Set<String> = [
            "state", "previous", "kind", "verb", "session", "turn", "request", "frame", "id", "stream",
            "item", "task", "model", "active", "code", "error_type", "stage", "outcome", "reason"
        ]

        init(directory: String? = ProcessInfo.processInfo.environment["FLOWDIVE_LOG_DIR"],
             limit: UInt64 = 8 * 1024 * 1024) {
            let location = directory.flatMap { $0.isEmpty ? nil : $0 } ?? "~/Library/Logs/FlowDive"
            let folder = (location as NSString).expandingTildeInPath
            self.file = URL(fileURLWithPath: folder).appendingPathComponent("mac.jsonl")
            self.limit = limit
        }

        func write(_ level: String, _ event: String, _ fields: [String: Any?]) {
            let now = Date()
            queue.async { [self] in
                var row: [String: Any] = [:]
                for (key, value) in fields {
                    if let number = value as? NSNumber {
                        row[key] = number
                    } else if Self.labels.contains(key), let label = value as? String, label.utf8.count <= 96,
                              label.utf8.allSatisfy({ (48...57).contains($0) || (65...90).contains($0)
                                  || (97...122).contains($0) || $0 == 45 || $0 == 46 || $0 == 95 }) {
                        row[key] = label
                    }
                }
                row["ts"] = now.ISO8601Format(.init(includingFractionalSeconds: true))
                row["pid"] = ProcessInfo.processInfo.processIdentifier
                row["level"] = level
                row["component"] = "mac"
                row["event"] = event
                guard JSONSerialization.isValidJSONObject(row),
                      var data = try? JSONSerialization.data(withJSONObject: row, options: .withoutEscapingSlashes)
                else { return }
                data.append(10)
                do {
                    if output == nil { try open() }
                    if size + UInt64(data.count) > limit {
                        try output?.close()
                        output = nil
                        let archive = file.appendingPathExtension("1")
                        if rename(file.path, archive.path) != 0 { return }
                        try open()
                    }
                    try output?.write(contentsOf: data)
                    size += UInt64(data.count)
                } catch {
                    output = nil
                }
            }
        }

        private func open() throws {
            try FileManager.default.createDirectory(at: file.deletingLastPathComponent(),
                                                    withIntermediateDirectories: true,
                                                    attributes: [.posixPermissions: 0o700])
            let fd = Darwin.open(file.path, O_WRONLY | O_CREAT | O_APPEND | O_NOFOLLOW | O_CLOEXEC, 0o600)
            guard fd >= 0 else { throw POSIXError(.EIO) }
            let stream = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
            size = try stream.seekToEnd()
            output = stream
        }
    }
}
