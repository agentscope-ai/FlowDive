import Foundation

enum SpeechEvent {
    case began, partial(String), final(String), unconfirmed(String)
}

/// Meter the outgoing mono PCM, after resampling. Keep only aggregate counts and a peak.
struct InputMeter {
    private(set) var packets = 0
    private(set) var bytes = 0
    private(set) var peak = 0
    private(set) var silentBytes = 0
    private(set) var quiet = false
    var silent: Bool { silentBytes >= 16000 * 2 * 3 }

    mutating func append(_ data: Data) {
        var magnitude = 0
        var energy: Int64 = 0
        data.withUnsafeBytes { raw in
            for sample in raw.bindMemory(to: Int16.self) {
                magnitude = max(magnitude, abs(Int(sample)))
                energy += Int64(sample) * Int64(sample)
            }
        }
        // About -38 dBFS. This only requests a final result, never authorizes an action.
        quiet = energy < Int64(data.count / 2) * 410 * 410
        packets += 1
        bytes += data.count
        peak = max(peak, magnitude)
        silentBytes = magnitude == 0 ? silentBytes + data.count : 0
    }

    mutating func resetWindow() {
        packets = 0
        bytes = 0
        peak = 0
    }
}

/// Cloud VAD owns the boundary. Track a fallback only while this utterance is open.
struct SpeechBoundary {
    private(set) var partial = ""
    private var updated: Int?
    private var quietBytes = 0
    var quietMS: Int { quietBytes / 32 }
    private(set) var stopped: Int?
    private(set) var finishing: Int?
    private(set) var expired = false

    mutating func begin(at ms: Int) {
        self = SpeechBoundary()
        updated = ms
    }

    mutating func recordAudio(bytes: Int, quiet: Bool) {
        guard updated != nil, stopped == nil, finishing == nil else { return }
        quietBytes = quiet ? quietBytes + bytes : 0
    }

    mutating func stop(at ms: Int) {
        guard updated != nil, stopped == nil else { return }
        stopped = ms
    }

    func finalTimedOut(at ms: Int) -> Bool {
        guard let end = finishing ?? stopped else { return false }
        return ms - end >= 2500
    }

    mutating func revise(_ text: String, at ms: Int) {
        if text != partial {
            partial = text
            updated = ms
        }
    }

    mutating func shouldFinish(at ms: Int) -> Bool {
        guard stopped == nil, finishing == nil, let updated else { return false }
        let stable = ms - updated
        let quiet = quietMS >= 1200 && stable >= 1600
        guard quiet || stable >= 6000 else { return false }
        expired = !quiet
        finishing = ms
        return true
    }

    func result(_ text: String?, at ms: Int) -> SpeechEvent {
        // A late final can arrive between watchdog ticks.
        guard !expired, !finalTimedOut(at: ms), let text,
              !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            return .unconfirmed(partial)
        }
        return .final(text)
    }
}

extension RealtimeSocket {
    nonisolated static let defaultSilenceMS = 400

    func listen(packets source: () throws -> AsyncStream<Data>, silenceMS: Int = defaultSilenceMS,
                threshold: Double = 0.4,
                input: @escaping (Bool) -> Void = { _ in },
                handle: (SpeechEvent) -> Void) async throws {
        try await configure([
            "modalities": ["text"], "input_audio_format": "pcm", "sample_rate": 16000,
            "input_audio_transcription": ["language": ProcessInfo.processInfo.environment["FLOWDIVE_LANGUAGE"] ?? "zh"],
            "turn_detection": ["type": "server_vad", "threshold": threshold, "silence_duration_ms": silenceMS]
        ])
        FlowLog.debug("asr.config", ["silence_ms": silenceMS, "threshold": threshold, "stream": streamID])
        let packets = try source()
        var boundary = SpeechBoundary()
        let start = ContinuousClock.now
        var lastPacket = start
        var failure: SpeechError?
        var item: String?
        var sentBytes = 0
        let watchdog = Task {
            while !Task.isCancelled {
                try await Task.sleep(for: .milliseconds(250))
                if boundary.finalTimedOut(at: FlowLog.elapsed(start)) {
                    FlowLog.error("asr.final_timeout", ["stream": streamID, "item": item,
                                                        "forced": boundary.finishing != nil])
                    close()
                    return
                }
                if FlowLog.elapsed(lastPacket) >= 5000 {
                    FlowLog.error("asr.stalled", ["stream": streamID, "gap_ms": FlowLog.elapsed(lastPacket)])
                    failure = .stalled
                    close()
                    return
                }
            }
        }
        let sender = Task {
            var meter = InputMeter()
            var silent: Bool?
            var window = start
            do {
                for await bytes in packets {
                    try Task.checkCancellation()
                    let gap = FlowLog.elapsed(lastPacket)
                    lastPacket = .now
                    meter.append(bytes)
                    boundary.recordAudio(bytes: bytes.count, quiet: meter.quiet)
                    try await send("input_audio_buffer.append", ["audio": bytes.base64EncodedString()])
                    sentBytes += bytes.count
                    try Task.checkCancellation()
                    if silent != meter.silent {
                        silent = meter.silent
                        FlowLog.info("asr.input", ["stream": streamID, "silent": meter.silent,
                                                   "elapsed_ms": FlowLog.elapsed(start)])
                        input(meter.silent)
                    }
                    if boundary.shouldFinish(at: FlowLog.elapsed(start)) {
                        FlowLog.info("asr.finish_requested", ["stream": streamID, "item": item, "quiet_ms": boundary.quietMS,
                                                             "sent_ms": sentBytes / 32, "expired": boundary.expired, "chars": boundary.partial.count])
                        try await send("session.finish")
                        return
                    }
                    if FlowLog.debugging, FlowLog.elapsed(window) >= 1000 {
                        FlowLog.debug("asr.audio", ["stream": streamID, "packets": meter.packets,
                                                    "bytes": meter.bytes, "peak": meter.peak, "last_gap_ms": gap,
                                                    "quiet_ms": boundary.quietMS,
                                                    "audio_ms": meter.bytes / 32, "elapsed_ms": FlowLog.elapsed(window)])
                        window = .now
                        meter.resetWindow()
                    }
                }
                if !Task.isCancelled {
                    FlowLog.error("asr.input_finished", ["stream": streamID])
                    failure = .audio
                    close()
                }
            } catch {
                if !Task.isCancelled {
                    FlowLog.error("asr.send_failed", ["stream": streamID, "code": (error as NSError).code])
                    close()
                }
            }
        }
        defer {
            sender.cancel()
            watchdog.cancel()
        }
        var began: ContinuousClock.Instant?
        while true {
            let kind: String, data: [String: Any]
            do { (kind, data) = try await receive() }
            catch {
                try Task.checkCancellation()
                if let failure { throw failure }
                if boundary.finishing != nil || boundary.finalTimedOut(at: FlowLog.elapsed(start)) {
                    handle(.unconfirmed(boundary.partial))
                    return
                }
                throw error
            }
            let id = data["item_id"] as? String
            if kind == "session.finished" {
                if began != nil { handle(.unconfirmed(boundary.partial)) }
                return
            }
            if kind == "input_audio_buffer.speech_started" {
                guard boundary.finishing == nil else { continue }
                boundary.begin(at: FlowLog.elapsed(start))
                item = id
                began = .now
                FlowLog.info("asr.vad_start", ["stream": streamID, "item": id, "elapsed_ms": FlowLog.elapsed(start),
                                               "audio_start_ms": data["audio_start_ms"], "sent_ms": sentBytes / 32])
                handle(.began)
            } else if let started = began, id == item {
                if kind == "input_audio_buffer.speech_stopped" {
                    boundary.stop(at: FlowLog.elapsed(start))
                    FlowLog.debug("asr.vad_stop", ["stream": streamID, "item": id,
                                                   "audio_end_ms": data["audio_end_ms"], "sent_ms": sentBytes / 32,
                                                   "quiet_ms": boundary.quietMS, "elapsed_ms": FlowLog.elapsed(started)])
                } else if kind.hasSuffix(".completed"), let text = data["transcript"] as? String {
                    item = nil
                    began = nil
                    let elapsed = FlowLog.elapsed(start)
                    FlowLog.info("asr.final", ["stream": streamID, "item": id, "chars": text.count,
                                               "late": boundary.finalTimedOut(at: elapsed),
                                               "forced": boundary.finishing != nil,
                                               "stop_to_final_ms": boundary.stopped.map { elapsed - $0 },
                                               "elapsed_ms": FlowLog.elapsed(started)])
                    handle(boundary.result(text, at: elapsed))
                    if boundary.finishing != nil { return }
                    boundary = SpeechBoundary()
                } else if kind.hasSuffix(".text") || kind.hasSuffix(".delta") {
                    let text = (data["text"] as? String ?? "") + (data["stash"] as? String ?? data["delta"] as? String ?? "")
                    FlowLog.debug("asr.partial", ["stream": streamID, "item": id, "chars": text.count,
                                                  "elapsed_ms": FlowLog.elapsed(started)])
                    if !text.isEmpty {
                        boundary.revise(text, at: FlowLog.elapsed(start))
                        handle(.partial(text))
                    }
                }
            } else {
                FlowLog.debug("asr.unmatched", ["stream": streamID, "kind": kind, "item": id, "active": item])
            }
        }
    }
}
