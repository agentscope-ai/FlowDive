import AppKit

@MainActor
enum VoiceFixture {
    static let bytesPerMS = 32  // 16 kHz mono Int16

    static func synthesize(_ text: String) async throws -> Data {
        try await EchoTest.synthesize(text)
    }

    static func replay(_ pcm: Data, to audio: AsyncStream<Data>.Continuation,
                       marker: Int, onMarker: () -> Void) async {
        let start = ContinuousClock.now
        let padded = pcm + Data(count: 2800 * bytesPerMS)
        for i in stride(from: 0, to: padded.count, by: 20 * bytesPerMS) {
            let next = min(padded.count, i + 20 * bytesPerMS)
            try? await ContinuousClock().sleep(until: start.advanced(by: .milliseconds(next / bytesPerMS)))
            if Task.isCancelled { return }
            if (i..<next).contains(marker) { onMarker() }
            audio.yield(padded.subdata(in: i..<next))
        }
        // Let the last silent packet finish uploading before closing the fixture.
        try? await Task.sleep(for: .milliseconds(150))
    }

    static func screen() throws -> (jpeg: String, width: Int, height: Int) {
        let width = 960, height = 600
        guard let bitmap = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: width, pixelsHigh: height,
                                            bitsPerSample: 8, samplesPerPixel: 3, hasAlpha: false, isPlanar: false,
                                            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0),
              let pixels = bitmap.bitmapData else { throw DiveError("Cannot create fixture") }
        pixels.initialize(repeating: 192, count: bitmap.bytesPerRow * height)
        guard let jpeg = bitmap.representation(using: .jpeg, properties: [:]) else { throw DiveError("Invalid JPEG") }
        return (jpeg.base64EncodedString(), width, height)
    }
}
