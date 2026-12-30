import SwiftUI

enum PanelLayout {
    static let width: CGFloat = 448
    static let barHeight: CGFloat = 64
    static let head: CGFloat = 52
    static let gap: CGFloat = 12
    static let noticeHeight: CGFloat = 30

    static func detailsHeight(for page: SessionModel.Page) -> CGFloat {
        page == .controls ? 488 : 286
    }

    static func size(page: SessionModel.Page?, notice: Bool = false) -> CGSize {
        let details = page.map { gap + detailsHeight(for: $0) } ?? 0
        let reminder = notice ? gap + noticeHeight : 0
        return CGSize(width: width, height: barHeight + details + reminder)
    }
}

/// Keep the same content, geometry and hit targets on both generations of macOS.
enum PanelMaterial {
    case automatic, frosted
}

extension Color {
    // Keep small symbols legible even on a strongly coloured desktop.
    static let panelBlue = Color(nsColor: NSColor(name: nil) { appearance in
        appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            ? NSColor(srgbRed: 0.60, green: 0.88, blue: 1, alpha: 1)
            : NSColor(srgbRed: 0.02, green: 0.33, blue: 0.72, alpha: 1)
    })
    static let panelGreen = Color(nsColor: NSColor(name: nil) { appearance in
        appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            ? NSColor(srgbRed: 0.54, green: 0.98, blue: 0.80, alpha: 1)
            : NSColor(srgbRed: 0.0, green: 0.45, blue: 0.29, alpha: 1)
    })
}

private struct PanelSurface<S: InsettableShape>: ViewModifier {
    let shape: S
    let material: PanelMaterial
    @Environment(\.accessibilityReduceTransparency) private var reduceTransparency
    @Environment(\.colorSchemeContrast) private var contrast
    @Environment(\.colorScheme) private var scheme

    @ViewBuilder func body(content: Content) -> some View {
        if reduceTransparency {
            content.background(Color(nsColor: .windowBackgroundColor), in: shape)
                .overlay(shape.strokeBorder(.primary.opacity(0.25)).allowsHitTesting(false))
        } else {
            let face = content
                .background {
                    shape.fill(.linearGradient(colors: [.white.opacity(scheme == .dark ? 0.10 : 0.24), .clear],
                                               startPoint: .top, endPoint: .bottom))
                }
                .overlay {
                    shape.inset(by: 0.65)
                        .stroke(rim, lineWidth: contrast == .increased ? 1.5 : 1)
                        .allowsHitTesting(false)
                }
            #if compiler(>=6.2)
            if #available(macOS 26, *), material == .automatic {
                face.glassEffect(.regular, in: shape)
            } else {
                face.background(.regularMaterial, in: shape)
            }
            #else
            face.background(.regularMaterial, in: shape)
            #endif
        }
    }

    private var rim: LinearGradient {
        let strength = scheme == .dark ? 0.56 : 0.92
        return LinearGradient(stops: [
            .init(color: .white.opacity(strength), location: 0),
            .init(color: .white.opacity(strength * 0.37), location: 0.19),
            .init(color: .white.opacity(0.06), location: 0.58),
            .init(color: .white.opacity(strength * 0.48), location: 1)
        ], startPoint: .top, endPoint: .bottom)
    }
}

extension View {
    func panelSurface<S: InsettableShape>(_ shape: S, material: PanelMaterial) -> some View {
        modifier(PanelSurface(shape: shape, material: material))
    }
}

struct RoundControl: ButtonStyle {
    var selected = false
    var filled = false
    var prominent = false
    var diameter: CGFloat = 42

    func makeBody(configuration: Configuration) -> some View {
        Face(label: configuration.label, pressed: configuration.isPressed, style: self)
    }

    private struct Face: View {
        let label: ButtonStyleConfiguration.Label
        let pressed: Bool
        let style: RoundControl
        @Environment(\.accessibilityReduceMotion) private var reduceMotion
        @Environment(\.isEnabled) private var enabled
        @State private var hovered = false

        var body: some View {
            label
                .foregroundStyle(style.prominent ? Color.black.opacity(0.80) : style.selected ? .panelBlue : .primary)
                .frame(width: style.diameter, height: style.diameter)
                .background {
                    if style.prominent {
                        Circle().fill(.linearGradient(colors: [.white, .white.opacity(0.70)],
                                                      startPoint: .top, endPoint: .bottom))
                            .overlay(Circle().strokeBorder(.white.opacity(0.6)))
                            .shadow(color: .black.opacity(0.10), radius: 3, y: 1)
                    } else if style.selected || style.filled {
                        Circle().fill(style.selected ? Color.panelBlue.opacity(0.15) : .primary.opacity(0.075))
                            .overlay(Circle().strokeBorder(.white.opacity(0.20), lineWidth: 0.7))
                    }
                    Circle().fill(.primary.opacity(pressed ? 0.14 : hovered && enabled ? 0.08 : 0))
                }
                .contentShape(Circle())
                .opacity(enabled ? 1 : 0.42)
                .scaleEffect(pressed && !reduceMotion ? 0.93 : 1)
                .animation(reduceMotion ? nil : .snappy(duration: 0.16), value: pressed)
                .animation(reduceMotion ? nil : .easeOut(duration: 0.14), value: hovered)
                .onHover { hovered = $0 }
        }
    }
}
