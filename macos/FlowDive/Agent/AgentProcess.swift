import Foundation

@MainActor
final class AgentProcess {
    private var process: Process?
    private var reader: Task<Void, Never>?
    private var timeout: Task<Void, Never>?

    func start(
        environment env: [String: String] = ProcessInfo.processInfo.environment,
        ready: @escaping (Int, String) -> Void,
        failed: @escaping (String) -> Void
    ) throws {
        stop()
        let started = ContinuousClock.now
        FlowLog.info("agent.launch")
        let interpreter = env["FLOWDIVE_PYTHON"].map { URL(fileURLWithPath: $0) }
            ?? Bundle.main.url(forResource: "python", withExtension: nil, subdirectory: "bin")
        guard let interpreter, FileManager.default.isExecutableFile(atPath: interpreter.path) else {
            throw DiveError("找不到本机 Python，请通过 make app 启动。")
        }

        let token = UUID().uuidString + UUID().uuidString
        let child = Process()
        let pipe = Pipe()
        child.executableURL = interpreter
        child.arguments = ["-m", "flowdive"]
        child.environment = env.merging(["FLOWDIVE_TOKEN": token]) { _, new in new }
        child.standardOutput = pipe
        child.terminationHandler = { [weak self] exited in
            Task { @MainActor in
                FlowLog.info("agent.exit", ["child": exited.processIdentifier, "status": exited.terminationStatus,
                                            "expected": self?.process !== exited])
                if self?.process === exited { failed("本机服务已退出") }
            }
        }
        try child.run()
        process = child
        FlowLog.debug("agent.started", ["child": child.processIdentifier])
        timeout = Task { [weak self] in
            try? await Task.sleep(for: .seconds(30))
            if !Task.isCancelled, self?.process === child {
                FlowLog.error("agent.timeout", ["elapsed_ms": FlowLog.elapsed(started)])
                failed("本机服务启动超时")
            }
        }
        reader = Task { [weak self] in
            do {
                for try await line in pipe.fileHandleForReading.bytes.lines {
                    guard self?.process === child, !Task.isCancelled else { return }
                    guard line.hasPrefix("FLOWDIVE_READY "),
                          let port = UInt16(line.dropFirst("FLOWDIVE_READY ".count)), port > 0 else { continue }
                    self?.timeout?.cancel()
                    FlowLog.info("agent.ready", ["port": Int(port), "elapsed_ms": FlowLog.elapsed(started)])
                    ready(Int(port), token)
                    return
                }
            } catch {
                if self?.process === child { failed("无法读取本机服务地址") }
            }
        }
    }

    func stop() {
        reader?.cancel()
        timeout?.cancel()
        guard let child = process else { return }
        process = nil
        guard child.isRunning else { return }
        FlowLog.info("agent.stop", ["child": child.processIdentifier])
        child.terminate()
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
            if child.isRunning { kill(child.processIdentifier, SIGKILL) }
        }
    }
}
