import AppKit

enum InputAccess: String {
    case denied, limited, granted

    static var current: Self {
        guard AXIsProcessTrusted() else { return .denied }
        return allows("") ? .granted : .limited
    }

    // A partial grant can cover one app and exclude the next one.
    static func allows(_ bundle: String) -> Bool {
        #if compiler(>=6.4)
        if #available(macOS 27.3, *) {
            let target = bundle.isEmpty ? kAXTrustedCheckTargetAllApplications : bundle as CFString
            return AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionTargetBundleIdentifier as String: target] as CFDictionary)
        }
        #endif
        return AXIsProcessTrusted()
    }

    @MainActor
    static func openSettings() -> Bool {
        if !AXIsProcessTrusted() {
            let prompt = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
            _ = AXIsProcessTrustedWithOptions([prompt: true] as CFDictionary)
        }
        // macOS can suppress repeat prompts after a previous denial.
        let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!
        let opened = NSWorkspace.shared.open(url)
        FlowLog.info("accessibility.settings", ["ok": opened])
        return opened
    }
}
