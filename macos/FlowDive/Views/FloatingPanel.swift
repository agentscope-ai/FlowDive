import SwiftUI

/// Store the full bar's lower-left corner. Opening a page can shift it temporarily.
struct PanelPlacement {
    private(set) var origin: CGPoint?
    private(set) var docked = false

    mutating func drag(to point: CGPoint, in area: CGRect) {
        origin = point
        // A wider release threshold keeps the edge from flickering during a vertical drag.
        docked = area.maxX - point.x - PanelLayout.width <= (docked ? 36 : 22)
    }

    func frame(in area: CGRect, size: CGSize, compact: Bool = false, dragging: Bool = false) -> CGRect {
        let right = area.maxX - 8
        let x = docked && !dragging ? right - size.width : origin?.x ?? (area.midX - size.width / 2)
        let y = origin?.y ?? (area.minY + 18)
        let full = CGRect(x: max(area.minX, min(x, right - size.width)).rounded(),
                          y: max(area.minY, min(y, area.maxY - size.height)).rounded(),
                          width: size.width, height: size.height)
        guard compact && docked else { return full }
        let side = PanelLayout.head
        return CGRect(x: full.maxX - side, y: full.minY + (PanelLayout.barHeight - side) / 2,
                      width: side, height: side)
    }
}

final class BarPresentation: ObservableObject {
    enum Mode { case floating, docked, compact }
    @Published var mode = Mode.floating
    var reveal: () -> Void = {}
}

@MainActor
final class FloatingPanel: NSPanel {
    private let model: SessionModel
    private let bar = BarPresentation()
    private var placement = PanelPlacement()
    private var displayID: CGDirectDisplayID?
    private var press: (event: NSEvent, start: CGPoint, offset: CGPoint)?
    private var dragging = false
    private var pendingFold: Task<Void, Never>?
    private var pinned: Bool { model.editing || model.page != nil || model.taskNotice != nil }
    private var targetScreen: NSScreen? { model.display.flatMap(NSScreen.display) ?? NSScreen.screens.first }
    private var size: CGSize { PanelLayout.size(page: model.page, notice: model.taskNotice != nil) }
    override var canBecomeKey: Bool { model.editing }
    override var canBecomeMain: Bool { false }

    init(model: SessionModel) {
        self.model = model
        super.init(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        isReleasedWhenClosed = false
        hidesOnDeactivate = false
        isFloatingPanel = true
        backgroundColor = .clear
        isOpaque = false
        level = .floating
        hasShadow = true
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
        let content = NSHostingView(rootView: FloatingBar(model: model, bar: bar) { [weak self] in self?.position() })
        content.sizingOptions = []
        // Keep the SwiftUI canvas full width while AppKit crops the unused hit area.
        // Resizing the canvas with the window would animate the bird from the left edge.
        let viewport = NSView(frame: CGRect(origin: .zero, size: PanelLayout.size(page: nil)))
        content.frame = viewport.bounds
        content.autoresizingMask = [.minXMargin, .height]
        viewport.addSubview(content)
        contentView = viewport
        viewport.addTrackingArea(NSTrackingArea(rect: .zero, options: [.activeAlways, .inVisibleRect, .mouseEnteredAndExited],
                                                owner: self, userInfo: nil))
        bar.reveal = { [weak self] in self?.reveal() }
    }

    func position(avoiding rect: CGRect? = nil) {
        guard let screen = targetScreen else { return }
        if displayID != screen.displayID {
            displayID = screen.displayID
            placement = PanelPlacement()
            bar.mode = .floating
            pendingFold?.cancel()
        }
        let area = screen.visibleFrame
        if pinned { reveal() }
        var next = placement.frame(in: area, size: size, compact: bar.mode == .compact, dragging: dragging)
        if let rect, next.intersects(rect) {
            // Move aside synchronously before the agent posts its click. Keep the user's anchor.
            let bottom = area.minY + 18
            let top = area.maxY - next.height - 18
            next.origin.y = rect.midY < area.midY ? top : bottom
        }
        if frame != next { setFrame(next, display: true) }
        if rect == nil, !next.contains(NSEvent.mouseLocation) { foldAfterDelay() }
    }

    // A mouse press on a SwiftUI button can either be a click or the start of a drag.
    // Forward the original click pair only when the pointer stayed within four points.
    override func sendEvent(_ event: NSEvent) {
        switch event.type {
        case .leftMouseDown:
            press = nil
            dragging = false
            let hit = event.locationInWindow
            guard hit.y >= 0, hit.y <= PanelLayout.barHeight,
                  !model.editing || hit.x <= 100 || hit.x >= frame.width - 100 else { break }
            pendingFold?.cancel()
            let grab = CGPoint(x: hit.x + PanelLayout.width - frame.width,
                               y: hit.y + max(0, PanelLayout.barHeight - frame.height) / 2)
            press = (event, convertPoint(toScreen: hit), grab)
            return
        case .leftMouseDragged, .leftMouseUp:
            guard let press else { break }
            let point = convertPoint(toScreen: event.locationInWindow)
            let released = event.type == .leftMouseUp
            if released { self.press = nil }
            if !dragging && hypot(point.x - press.start.x, point.y - press.start.y) < 4 {
                guard released else { return }
                if bar.mode == .compact { reveal(); return }
                super.sendEvent(press.event)
                super.sendEvent(event)
                return
            }
            guard let screen = targetScreen else { return }
            dragging = !released
            let origin = CGPoint(x: point.x - press.offset.x, y: point.y - press.offset.y)
            placement.drag(to: origin, in: screen.visibleFrame)
            let next: BarPresentation.Mode = placement.docked ? .docked : .floating
            if bar.mode != next { transition(to: next) }
            position()
            if released { foldAfterDelay() }
            return
        default: break
        }
        super.sendEvent(event)
    }

    override func mouseEntered(with event: NSEvent) { reveal() }
    override func mouseExited(with event: NSEvent) { foldAfterDelay() }

    private func reveal() {
        pendingFold?.cancel()
        guard bar.mode == .compact, let screen = targetScreen else { return }
        // Expand the native hit area before animating the glass, with its right edge fixed.
        setFrame(placement.frame(in: screen.visibleFrame, size: size), display: true)
        transition(to: .docked)
    }

    private func foldAfterDelay() {
        guard bar.mode == .docked, !pinned, press == nil else { return }
        pendingFold?.cancel()
        pendingFold = Task { [weak self] in
            do { try await Task.sleep(for: .milliseconds(380)) } catch { return }
            guard let self, self.bar.mode == .docked, !self.pinned, self.press == nil else { return }
            self.transition(to: .compact)
        }
    }

    private func transition(to mode: BarPresentation.Mode) {
        let reduced = NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        let animation: Animation? = reduced ? nil : .smooth(duration: mode == .compact ? 0.24 : 0.28)
        withAnimation(animation, completionCriteria: .logicallyComplete) {
            bar.mode = mode
        } completion: { [weak self] in
            // A collapsed panel must never intercept clicks in the invisible part of the bar.
            guard let self, mode == .compact, self.bar.mode == .compact else { return }
            self.position()
        }
    }

    func endSession() {
        pendingFold?.cancel()
        dragging = false
        press = nil
        orderOut(nil)
    }
}
