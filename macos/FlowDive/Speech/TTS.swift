import Foundation

extension RealtimeSocket {
    static func sentences(_ text: String) -> [String] {
        var result: [String] = []
        var sentence = ""
        for character in text {
            sentence.append(character)
            if "。！？!?\n".contains(character) || sentence.count >= 240 {
                result.append(sentence)
                sentence = ""
            }
        }
        if !sentence.isEmpty { result.append(sentence) }
        return result.filter { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    }

    func synthesize(_ sentences: AsyncStream<String>, onSentence: (String) -> Void = { _ in },
                    play: (Data) throws -> Void) async throws {
        let english = ProcessInfo.processInfo.environment["FLOWDIVE_LANGUAGE"] == "en"
        try await configure([
            "voice": "Cherry", "mode": "commit", "language_type": english ? "English" : "Chinese",
            "response_format": "pcm", "sample_rate": 16000
        ])
        var index = 0
        for await sentence in sentences {
            index += 1
            onSentence(sentence)
            let start = ContinuousClock.now
            var count = 0
            FlowLog.debug("tts.sentence", ["stream": streamID, "index": index, "chars": sentence.count])
            try Task.checkCancellation()
            try await send("input_text_buffer.append", ["text": sentence])
            try await send("input_text_buffer.commit")
            while true {
                let (kind, data) = try await receive()
                if kind == "session.finished" { throw SpeechError.protocolError }
                if kind == "response.done" {
                    guard let response = data["response"] as? [String: Any],
                          response["status"] as? String == "completed", count > 0
                    else { throw SpeechError.protocolError }
                    FlowLog.info("tts.done", ["stream": streamID, "index": index, "bytes": count,
                                              "elapsed_ms": FlowLog.elapsed(start)])
                    break
                }
                if kind == "response.audio.delta" {
                    guard let base64 = data["delta"] as? String, let bytes = Data(base64Encoded: base64),
                          !bytes.isEmpty, bytes.count.isMultiple(of: 2) else { throw SpeechError.protocolError }
                    try play(bytes)
                    if count == 0 {
                        FlowLog.info("tts.first_audio", ["stream": streamID, "index": index,
                                                        "elapsed_ms": FlowLog.elapsed(start)])
                    }
                    count += bytes.count
                }
            }
        }
        try await send("session.finish")
    }
}

/// Snapshot of the sentence reaching the speaker when the recognizer detected speech.
struct PlaybackEcho {
    let sentence: String
    let playedMS: Int
    var renderedAt = ContinuousClock.now
    var isRecent: Bool { renderedAt.duration(to: .now) < .milliseconds(500) }

    func matches(_ transcript: String, answering: Bool = false) -> Bool {
        guard playedMS > 0, !VoiceInput.cancelsTask(transcript) else { return false }
        func compact(_ text: String) -> String {
            text.lowercased().filter { $0.isLetter || $0.isNumber }
        }
        let fragment = compact(transcript)
        let words = compact(sentence)
        // Estimate a small window around rendered PCM. Never search the rest of the reply.
        let rate = words.first?.isASCII == true ? 16 : 6
        guard (2...rate).contains(fragment.count) else { return false }
        let end = (playedMS + 350) * rate / 1000
        // Users often answer by repeating one of the choices in a question.
        if answering { return playedMS <= 1200 && words.prefix(end).hasPrefix(fragment) }
        return words.prefix(end).suffix(rate * 2).contains(fragment)
    }
}
