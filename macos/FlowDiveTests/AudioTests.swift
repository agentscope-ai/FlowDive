import AVFoundation
import XCTest
@testable import FlowDive

final class AudioTests: XCTestCase {
    private func packet(_ channels: [Float]) throws -> AVAudioPCMBuffer {
        let layout = try XCTUnwrap(AVAudioChannelLayout(layoutTag: kAudioChannelLayoutTag_DiscreteInOrder | UInt32(channels.count)))
        let format = AVAudioFormat(standardFormatWithSampleRate: 48000, channelLayout: layout)
        let buffer = try XCTUnwrap(AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 2048))
        buffer.frameLength = buffer.frameCapacity
        let samples = try XCTUnwrap(buffer.floatChannelData)
        for (channel, level) in channels.enumerated() {
            for frame in 0..<Int(buffer.frameLength) { samples[channel][frame] = level }
        }
        return buffer
    }

    private func level(_ bytes: Data) throws -> Float {
        guard bytes.count >= 2 else { throw SpeechError.audio }
        let last = bytes.withUnsafeBytes { $0.loadUnaligned(fromByteOffset: bytes.count - 2, as: Int16.self) }
        return Float(last) / 32768
    }

    @MainActor
    func testProbeGatePreservesTimingAndKeepsBoundary() {
        let frame = [Int16](repeating: -104, count: 320).withUnsafeBytes { Data($0) }
        XCTAssertEqual(VADProbe.gated(frame, floor: 0), frame)
        XCTAssertEqual(VADProbe.gated(frame, floor: 104), frame)
        XCTAssertEqual(VADProbe.gated(frame, floor: 260), Data(count: frame.count))
    }

    @MainActor
    func testProbeScalesBothPolaritiesAndRejectsSilence() throws {
        let frame = [Int16.min, Int16.max].withUnsafeBytes { Data($0) }
        let soft = try VADProbe.scaled(frame, db: -51)
        XCTAssertEqual(soft.withUnsafeBytes { Array($0.bindMemory(to: Int16.self)) }, [-92, 92])
        XCTAssertThrowsError(try VADProbe.scaled(Data(count: 640), db: -25))
    }

    func testPlaybackWaitsForBothCloudAndPlayer() {
        var progress = PlaybackProgress()
        progress.queued = 3200
        progress.synthesized = true
        XCTAssertFalse(progress.complete)
        progress.played = 640
        XCTAssertFalse(progress.complete)
        progress.played = 3200
        XCTAssertTrue(progress.complete)
    }

    func testSilenceBetweenSentencesIsNotTheEnd() {
        var progress = PlaybackProgress(queued: 3200, played: 3200)
        XCTAssertFalse(progress.complete)
        progress.queued += 640
        progress.synthesized = true
        XCTAssertFalse(progress.complete)
        progress.played += 640
        XCTAssertTrue(progress.complete)
        XCTAssertFalse(PlaybackProgress(synthesized: true).complete)
    }

    func testDiscreteChannelsPreferProcessedVoiceEvenWhenOtherChannelsAreLouder() throws {
        let voice = try packet([0.1, -0.6, 0.9, 0])
        let converter = try MicrophonePCM(source: voice.format)
        XCTAssertEqual(try level(converter.convert(voice)), 0.1, accuracy: 0.001)
        let echo = try packet([0, -0.6, 0.9, 0])
        XCTAssertEqual(try level(converter.convert(echo)), 0, accuracy: 0.001)
    }

    func testSilentPrimaryUsesSecondaryUntilProcessedVoiceAppears() throws {
        let silence = try packet([0, 0])
        let converter = try MicrophonePCM(source: silence.format)
        XCTAssertEqual(try level(converter.convert(silence)), 0)
        XCTAssertEqual(try level(converter.convert(packet([0, -0.2]))), -0.2, accuracy: 0.001)
        XCTAssertEqual(try level(converter.convert(packet([0.1, -0.2]))), 0.1, accuracy: 0.001)
    }
}
