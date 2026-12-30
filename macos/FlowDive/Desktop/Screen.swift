import AppKit
import ScreenCaptureKit
import VideoToolbox

extension NSScreen {
    var displayID: CGDirectDisplayID {
        (deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber)?.uint32Value ?? 0
    }

    static func display(_ id: CGDirectDisplayID) -> NSScreen? {
        screens.first { $0.displayID == id }
    }

    static func appKitPoint(_ point: CGPoint) -> CGPoint {
        CGPoint(x: point.x, y: (screens.first?.frame.maxY ?? 0) - point.y)
    }
}

/// Model coordinates refer to JPEG pixels, CGEvents use global top-left display points.
struct Canvas {
    let bounds: CGRect
    let width, height: Int

    init(_ bounds: CGRect) {
        self.bounds = bounds
        let ratio = min(1280 / bounds.width, 1280 / bounds.height)
        width = max(16, Int((bounds.width * ratio / 16).rounded()) * 16)
        height = max(16, Int((bounds.height * ratio / 16).rounded()) * 16)
    }

    func point(_ x: Int?, _ y: Int?) throws -> CGPoint {
        guard let x, let y, (0..<width).contains(x), (0..<height).contains(y) else {
            throw DiveError("坐标超出当前画面")
        }
        return CGPoint(
            x: bounds.minX + (CGFloat(x) + 0.5) * bounds.width / CGFloat(width),
            y: bounds.minY + (CGFloat(y) + 0.5) * bounds.height / CGFloat(height)
        )
    }

    func cursor(at point: CGPoint) -> CursorPosition? {
        guard bounds.contains(point) else { return nil }
        return CursorPosition(
            x: Int((point.x - bounds.minX) / bounds.width * CGFloat(width)),
            y: Int((point.y - bounds.minY) / bounds.height * CGFloat(height))
        )
    }
}

struct TargetChanged: RecoverableActionError {
    let reason = ActionReason.targetChanged
    var errorDescription: String? {
        localized("目标区域已变化，请根据新画面重新定位", "Target changed. Locate it again on the new screen.")
    }
}

struct ScreenFrame {
    let id = UUID().uuidString.lowercased()
    let display: CGDirectDisplayID
    let canvas: Canvas
    let focus: WindowFocus
    let image: CGImage
    var afterMS: Int?
    var cursor: CursorPosition?

    // ScreenCaptureKit timestamps and input completion share the host clock.
    static func captureTime(_ timestamp: CMTime, received: CMTime) -> CMTime {
        timestamp.isNumeric && timestamp > .zero && timestamp <= received ? timestamp : received
    }

    @MainActor
    static func capture(display: CGDirectDisplayID, after input: CMTime? = nil) async throws -> ScreenFrame {
        guard CGPreflightScreenCaptureAccess() else { throw DiveError("请允许屏幕录制") }
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let screen = content.displays.first(where: { $0.displayID == display }),
              NSScreen.display(display) != nil else { throw DiveError("共享屏幕已断开，请重选") }
        let exclusions = content.applications.filter { $0.processID == getpid() }
        let filter = SCContentFilter(display: screen, excludingApplications: exclusions, exceptingWindows: [])
        let canvas = Canvas(CGDisplayBounds(display))
        let config = SCStreamConfiguration()
        config.pixelFormat = kCVPixelFormatType_32BGRA
        config.width = canvas.width
        config.height = canvas.height
        config.showsCursor = false // Keep verification pixels clean. Add the arrow only to the JPEG.
        config.scalesToFit = true
        config.preservesAspectRatio = false
        // Dismissing a panel and activating its result can cause two successive window changes.
        // Retry only the observation, never the action or its preflight.
        for attempt in 0...(input == nil ? 0 : 2) {
            try Task.checkCancellation()
            if attempt > 0 {
                FlowLog.info("screen.retry", ["attempt": attempt])
                try await Task.sleep(for: .milliseconds(100))
            }
            let focus = WindowFocus()
            let sample = try await SCScreenshotManager.captureSampleBuffer(contentFilter: filter, configuration: config)
            let received = CMClock.hostTimeClock.time
            let cursor = CGEvent(source: nil).flatMap { canvas.cursor(at: $0.location) }
            try Task.checkCancellation()
            let taken = captureTime(sample.presentationTimeStamp, received: received)
            if let input, taken < input { continue }
            guard CGDisplayBounds(display) == canvas.bounds else { throw DiveError("共享屏幕已变化") }
            guard focus.sameWindow(as: WindowFocus()) else { continue }
            var image: CGImage?
            guard let pixels = sample.imageBuffer,
                  VTCreateCGImageFromCVPixelBuffer(pixels, options: nil, imageOut: &image) == noErr,
                  let image, image.width == config.width, image.height == config.height else {
                throw DiveError("无法读取共享屏幕画面")
            }
            let afterMS = input.map { Int(((taken - $0).seconds * 1000).rounded()) }
            FlowLog.debug("screen.sample", ["sample_time": taken != received, "after_ms": afterMS,
                                            "delivery_ms": Int(((received - taken).seconds * 1000).rounded())])
            return ScreenFrame(display: display, canvas: canvas, focus: focus, image: image,
                               afterMS: afterMS, cursor: cursor)
        }
        throw DiveError("无法获取当前窗口的新画面，请重试")
    }

    @MainActor
    private static let arrow: (image: CGImage, rect: CGRect)? = {
        let cursor = NSCursor.arrow
        let icon = cursor.image
        guard let image = icon.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return nil }
        let scale: CGFloat = 0.8
        let rect = CGRect(x: -cursor.hotSpot.x * scale, y: (cursor.hotSpot.y - icon.size.height) * scale,
                          width: icon.size.width * scale, height: icon.size.height * scale)
        return (image, rect)
    }()

    func encode() async throws -> String {
        let bitmap = NSBitmapImageRep(cgImage: image)
        if let cursor {
            guard let arrow = await Self.arrow, let context = NSGraphicsContext(bitmapImageRep: bitmap) else {
                throw DiveError("无法绘制鼠标位置")
            }
            // The screenshot origin is top-left, the bitmap context origin is bottom-left.
            let target = arrow.rect.offsetBy(dx: CGFloat(cursor.x), dy: CGFloat(image.height - cursor.y))
            context.cgContext.draw(arrow.image, in: target)
        }
        guard let data = bitmap.representation(using: .jpeg, properties: [.compressionFactor: 0.75]),
              data.count <= 4 << 20 else { throw DiveError("画面编码失败") }
        return data.base64EncodedString()
    }

    @MainActor
    func verifyPixels(_ action: DesktopAction) async throws {
        let fresh = try await Self.capture(display: display)
        guard fresh.canvas.bounds == canvas.bounds, focus.sameWindow(as: fresh.focus) else {
            throw DiveError("共享屏幕或窗口已改变，未执行")
        }
        guard let x = action.x, let y = action.y else { throw DiveError("缺少目标坐标") }
        guard Self.matches(image, fresh.image, x, y) else { throw TargetChanged() }
        if let x = action.x2, let y = action.y2, !Self.matches(image, fresh.image, x, y) {
            throw TargetChanged()
        }
    }

    /// Compare uncompressed local crops. Tolerate tiny variations in antialiasing.
    static func matches(_ before: CGImage, _ after: CGImage, _ x: Int, _ y: Int) -> Bool {
        let bounds = CGRect(x: 0, y: 0, width: before.width, height: before.height)
        let region = CGRect(x: x - 24, y: y - 24, width: 48, height: 48).intersection(bounds)
        guard before.width == after.width, before.height == after.height, !region.isEmpty else { return false }
        func crop(_ image: CGImage) -> [UInt8]? {
            guard let part = image.cropping(to: region),
                  let context = CGContext(data: nil, width: part.width, height: part.height,
                                          bitsPerComponent: 8, bytesPerRow: part.width * 4,
                                          space: CGColorSpaceCreateDeviceRGB(),
                                          bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue),
                  let data = context.data else { return nil }
            context.draw(part, in: CGRect(origin: .zero, size: region.size))
            return withExtendedLifetime(context) {
                Array(UnsafeBufferPointer(start: data.assumingMemoryBound(to: UInt8.self),
                                          count: part.width * part.height * 4))
            }
        }
        guard let a = crop(before), let b = crop(after) else { return false }
        var changed = 0
        for i in stride(from: 0, to: a.count, by: 4) {
            if (0...2).contains(where: { abs(Int(a[i + $0]) - Int(b[i + $0])) > 24 }) { changed += 1 }
        }
        return changed <= a.count / 800
    }
}
