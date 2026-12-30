import AppKit
import UniformTypeIdentifiers

enum OpenTarget: Equatable {
    case application(String)
    case file(URL)
    case web(URL)

    init(_ text: String) throws {
        guard !text.isEmpty, !text.contains(where: \.isNewline) else { throw DiveError("缺少明确的打开目标") }
        if text.hasPrefix("/") || text.hasPrefix("~/") {
            self = .file(URL(fileURLWithPath: (text as NSString).expandingTildeInPath).resolvingSymlinksInPath())
        } else if let url = URL(string: text), ["http", "https"].contains(url.scheme?.lowercased()),
                  url.host?.isEmpty == false, url.user == nil, url.password == nil {
            self = .web(url)
        } else if !text.contains("/"), !text.contains(":") {
            self = .application(text)
        } else {
            throw DiveError("请使用应用名、完整网址或绝对路径")
        }
    }

    @MainActor
    func open(on display: CGRect, onSend: () throws -> Void = {}) async throws -> String {
        let workspace = NSWorkspace.shared
        switch self {
        case .web(let url):
            try onSend()
            try BrowserWindow.preferSharedDisplay(display, for: url)
            try Task.checkCancellation()
            guard workspace.open(url) else { throw DiveError("无法打开网址") }
        case .file(let url):
            let info = try url.resourceValues(forKeys: [.contentTypeKey, .isExecutableKey, .isDirectoryKey])
            guard !(info.isExecutable == true && info.isDirectory != true),
                  let type = info.contentType,
                  !type.conforms(to: .executable), !type.conforms(to: .script), !type.conforms(to: .application) else {
                throw DiveError("不能用文件入口执行程序")
            }
            try onSend()
            if type.conforms(to: .html) {
                try BrowserWindow.preferSharedDisplay(display, for: url)
                try Task.checkCancellation()
            }
            guard workspace.open(url) else { throw DiveError("无法打开文件") }
        case .application(let name):
            let url = try await Self.installedApplication(name)
            try Task.checkCancellation()
            try onSend()
            _ = try await workspace.openApplication(at: url, configuration: .init())
            FlowLog.info("open.accepted")
        }
        return "系统已接收打开请求，结果待核实"
    }

    @MainActor
    static func installedApplication(_ name: String) async throws -> URL {
        let running = NSWorkspace.shared.runningApplications
            .filter { $0.activationPolicy == .regular }.compactMap(\.bundleURL)
        return try await ApplicationLookup.find(name, running: running)
    }
}

struct AppLookupError: RecoverableActionError {
    let candidates: [String]
    var reason: ActionReason { candidates.isEmpty ? .appNotFound : .appAmbiguous }
    var errorDescription: String? {
        guard !candidates.isEmpty else { return "未找到名称匹配的应用" }
        let names = candidates.prefix(6).map { String(reflecting: $0) }.joined(separator: ", ")
        return "匹配到 \(candidates.count) 个应用，候选名称 \(names.prefix(1500))"
    }
}

enum ApplicationLookup {
    private static let languages = Bundle.main.localizations.map { Locale.Language(identifier: $0) }

    // Bundle metadata can require disk I/O. Keep it off the main actor.
    static func find(_ name: String, running: [URL]) async throws -> URL {
        let fm = FileManager.default
        let roots = fm.urls(for: .applicationDirectory, in: [.userDomainMask, .localDomainMask, .systemDomainMask])
        var apps = Set(running)
        for root in roots + roots.map({ $0.appendingPathComponent("Utilities") }) {
            let files = try? fm.contentsOfDirectory(at: root, includingPropertiesForKeys: nil, options: .skipsHiddenFiles)
            apps.formUnion((files ?? []).filter { $0.pathExtension == "app" })
        }
        return try resolve(name, among: apps)
    }

    static func resolve(_ name: String, among apps: Set<URL>) throws -> URL {
        let query = key(name)
        guard !query.isEmpty else { throw DiveError("缺少明确的应用名") }
        var matches = Set<URL>()
        for url in apps {
            try Task.checkCancellation()
            guard let bundle = Bundle(url: url) else { continue }
            var names = [url.lastPathComponent, FileManager.default.displayName(atPath: url.path)]
            for field in ["CFBundleName", "CFBundleDisplayName"] {
                if let base = bundle.infoDictionary?[field] as? String { names.append(base) }
                if let localized = bundle.object(forInfoDictionaryKey: field) as? String { names.append(localized) }
                // The spoken language can differ from the system's preferred language.
                if #available(macOS 15.4, *) {
                    for language in languages {
                        let label = bundle.localizedString(forKey: field, value: nil, table: "InfoPlist",
                                                           localizations: [language])
                        if label != field { names.append(label) }
                    }
                }
            }
            if names.contains(where: { key($0) == query }) {
                matches.insert(url.resolvingSymlinksInPath().standardizedFileURL)
            }
        }
        FlowLog.info("open.lookup", ["candidates": apps.count, "matches": matches.count])
        guard matches.count == 1, let target = matches.first else {
            throw AppLookupError(candidates: matches.map { $0.deletingPathExtension().lastPathComponent }.sorted())
        }
        return target
    }

    private static func key(_ value: String) -> String {
        var result = value.folding(options: [.caseInsensitive, .widthInsensitive], locale: nil)
            .filter { !$0.isWhitespace }
        if result.hasSuffix(".app") { result.removeLast(4) }
        return result
    }
}
