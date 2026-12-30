import Foundation

/// Isolated, opt-in comparison. Capture once and reuse the identical PCM for both stages.
@MainActor
enum VADProbe {
    struct Sample {
        let name: String
        let pcm: Data
        let expected: String?
        let backlogMS: Int
    }

    private static func room() async throws -> Data {
        let audio = SpeechAudio()
        let packets = try audio.start()
        let timeout = Task {
            try await Task.sleep(for: .seconds(13))
            audio.stop()
        }
        defer { timeout.cancel(); audio.stop() }
        var pcm = Data()
        for await packet in packets {
            pcm.append(packet)
            if pcm.count >= 320000 { return pcm.prefix(320000) }
        }
        throw SpeechError.audio
    }

    private static func rms(_ pcm: Data) -> Double {
        pcm.withUnsafeBytes { raw in
            let samples = raw.bindMemory(to: Int16.self)
            let energy = samples.reduce(0.0) { $0 + Double($1) * Double($1) }
            return sqrt(energy / Double(samples.count))
        }
    }

    static func scaled(_ pcm: Data, db: Int) throws -> Data {
        let level = rms(pcm)
        guard level > 0 else { throw SpeechError.audio }
        let gain = 32768 * pow(10, Double(db) / 20) / level
        var copy = pcm
        copy.withUnsafeMutableBytes { raw in
            let samples = raw.bindMemory(to: Int16.self)
            for i in samples.indices {
                samples[i] = Int16(clamping: Int((Double(samples[i]) * gain).rounded()))
            }
        }
        return copy
    }

    // Replace quiet frames with silence so the cloud still sees every millisecond.
    static func gated(_ frame: Data, floor: Int) -> Data {
        floor > 0 && rms(frame) < Double(floor) ? Data(count: frame.count) : frame
    }

    private static func samples() async throws -> [Sample] {
        var cases: [Sample] = []
        for (name, text) in [("sky", "蓝色天空"), ("open", "打开QQ音乐"), ("pause", "暂停音乐"), ("stop", "停")] {
            let raw = try await EchoTest.synthesize(text)
            for db in [-25, -42, -51] {
                let pcm = try scaled(raw, db: db)
                cases.append(Sample(name: "\(name)\(db)", pcm: pcm, expected: text, backlogMS: 0))
            }
            if name == "sky" {
                cases.append(Sample(name: "burst-sky", pcm: try scaled(raw, db: -25), expected: text, backlogMS: 400))
            }
        }
        let recording = try await room()
        var ambient: [Sample] = []
        for index in 1...2 {
            let pcm = recording.subdata(in: ((index - 1) * 160000)..<(index * 160000))
            FlowLog.info("test.room", ["id": index, "rms": rms(pcm)])
            for lag in [0, 400] {
                ambient.append(Sample(name: "room\(index)-\(lag)", pcm: pcm, expected: nil, backlogMS: lag))
            }
        }
        return ambient + cases
    }

    private static func trial(_ phase: String, _ sample: Sample, threshold: Double, floor: Int) async throws -> Bool {
        guard let asr = RealtimeSocket(model: "qwen3-asr-flash-realtime") else { throw SpeechError.protocolError }
        let (packets, sink) = AsyncStream<Data>.makeStream()
        var feeder: Task<Void, Never>?
        defer { feeder?.cancel(); sink.finish(); asr.close() }
        let lead = sample.expected != nil && sample.backlogMS == 0 ? 200 * 32 : 0
        let end = lead + sample.pcm.count
        let audio = Data(count: lead) + sample.pcm + Data(count: 4500 * 32)
        var first, last: ContinuousClock.Instant?
        var starts = 0, drafts = 0, finals = 0, muted = 0
        var onset = -1, latency = -1
        var finished = false, matched = false
        func normalize(_ text: String) -> String {
            text.lowercased().filter { $0.isLetter || $0.isNumber }
        }
        do {
            try await asr.listen(packets: {
                feeder = Task {
                    let origin = ContinuousClock.now
                    for offset in stride(from: 0, to: audio.count, by: 640) {
                        let next = min(audio.count, offset + 640)
                        let delay = max(0, next / 32 - sample.backlogMS)
                        try? await ContinuousClock().sleep(until: origin.advanced(by: .milliseconds(delay)))
                        if Task.isCancelled { return }
                        let frame = audio.subdata(in: offset..<next)
                        let sent = gated(frame, floor: floor)
                        if offset == lead { first = .now }
                        if (offset..<next).contains(end - 1) { last = .now }
                        if offset >= lead && offset < end && sent != frame { muted += 1 }
                        sink.yield(sent)
                        if next >= end + 1600 * 32 && starts == finals + drafts { break }
                    }
                    try? await Task.sleep(for: .milliseconds(150))
                    if Task.isCancelled { return }
                    finished = true
                    asr.close()
                }
                return packets
            }, threshold: threshold) { event in
                switch event {
                case .began:
                    starts += 1
                    if starts == 1 { onset = first.map(FlowLog.elapsed) ?? -1 }
                case .partial: break
                case .unconfirmed: drafts += 1
                case .final(let text):
                    finals += 1
                    latency = last.map(FlowLog.elapsed) ?? -1
                    if let expected = sample.expected { matched = normalize(text) == normalize(expected) }
                }
            }
        } catch {
            if !finished { throw error }
        }
        let clean = sample.expected == nil ? starts == 0 : starts == 1 && finals == 1 && matched
        let ok = clean && last != nil && drafts == 0
        print(phase, sample.name, threshold, floor, asr.streamID, starts, finals, drafts, onset, latency,
              muted, sample.pcm.count / 32, last != nil, ok, separator: "\t")
        fflush(stdout)
        return ok
    }

    private static func test(_ phase: String, _ sample: Sample, _ threshold: Double, _ floor: Int) async throws -> Bool {
        do { return try await trial(phase, sample, threshold: threshold, floor: floor) }
        catch {
            try await Task.sleep(for: .milliseconds(500))
            return try await trial(phase, sample, threshold: threshold, floor: floor)
        }
    }

    static func run() async throws -> Bool {
        let cases = try await samples()
        print("phase\tcase\tthreshold\tfloor\tstream\tstarts\tfinals\tdrafts\tonset_ms\tfinal_ms\tmuted_frames\tlength_ms\tqueued\tok")
        let levels = [0.2, 0.4, 0.6]
        var scores = [0, 0, 0]
        for sample in cases {
            async let low = test("A", sample, levels[0], 0)
            async let mid = test("A", sample, levels[1], 0)
            async let high = test("A", sample, levels[2], 0)
            let results = try await [low, mid, high]
            // Prefer normal commands, then quiet rooms, then low-volume commands. Keep the lowest threshold on ties.
            let weight = sample.expected == nil ? 10 : (sample.name.hasSuffix("-25") || sample.backlogMS > 0 ? 100 : 1)
            for i in results.indices where results[i] { scores[i] += weight }
        }
        let chosen = levels[scores.indices.max { scores[$0] < scores[$1] } ?? 0]
        for sample in cases {
            async let control = test("B", sample, chosen, 0)
            async let mild = test("B", sample, chosen, 104)
            async let strong = test("B", sample, chosen, 260)
            _ = try await (control, mild, strong)
        }
        return true
    }
}
