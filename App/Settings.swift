import Foundation

enum Files {
    #if FLOWTYPE_PREVIEW
    static let home = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    #else
    static let home = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".config/flowtype")
    #endif
    static func url(_ name: String) -> URL { home.appendingPathComponent(name) }
    static func dictionary(_ name: String) -> [String:Any] {
        guard let data = try? Data(contentsOf: url(name)),
              let value = try? JSONSerialization.jsonObject(with: data) as? [String:Any] else { return [:] }
        return value
    }
    static func store(_ object: [String:Any], _ name: String) throws {
        let data = try JSONSerialization.data(withJSONObject: object, options: [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes])
        try data.write(to: url(name), options: .atomic)
        try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url(name).path)
    }
}

struct Preferences: Equatable {
    static let polishLevels = ["raw", "natural", "concise"]
    static let localQwenURL = "http://127.0.0.1:49362/v1"
    static let localQwenModel = "local-qwen3"

    var language: String
    var microphone: String
    var appearance: String
    var triggerKey: String
    var dual: Bool
    var silence: Int
    var tail: Double
    var lines: Int
    var mute: Bool
    var sound: Bool
    var soundVolume: Double
    var polishLevel: String
    var appStyle: Bool
    var fastPath: Bool
    var learnFillers: Bool
    var provider: String
    var model: String
    var base: String
    var vocabulary: [String]
    var pasteApps: [String]
    var timeout: Int

    init() {
        let dict = Files.dictionary("config.json")
        let preference = dict["language"] as? String ?? "system"
        language = ["zh-Hans", "en"].contains(preference) ? preference : "system"
        microphone = dict["microphone"] as? String ?? ""
        appearance = dict["appearance"] as? String ?? "system"
        triggerKey = dict["trigger_key"] as? String == "option" ? "option" : "fn"
        dual = dict["trigger"] as? String == "dual"
        silence = min(1000, max(0, dict["silence_ms"] as? Int ?? 50))
        tail = min(3, max(0, dict["tail_seconds"] as? Double ?? 0.3))
        lines = min(20, max(0, dict["ocr_lines"] as? Int ?? 6))
        mute = dict["mute"] as? Bool ?? false
        sound = dict["sound"] as? Bool ?? true
        soundVolume = min(1, max(0.1, dict["sound_volume"] as? Double ?? 0.55))
        let level = dict["polish_level"] as? String ?? "natural"
        polishLevel = Self.polishLevels.contains(level) ? level : "natural"
        appStyle = dict["app_style"] as? Bool ?? true
        fastPath = dict["fast_path"] as? Bool ?? true
        learnFillers = dict["learn_fillers"] as? Bool ?? true
        provider = dict["provider"] as? String ?? "openai"
        model = dict["model"] as? String ?? "deepseek-flash"
        base = dict["base_url"] as? String ?? "https://api.deepseek.com/v1"
        vocabulary = dict["vocabulary"] as? [String] ?? []
        // Bundle identifiers compare case-insensitively on macOS; keep one canonical form.
        pasteApps = Preferences.canonical(dict["paste_apps"] as? [String] ?? [])
        timeout = min(15000, max(100, dict["timeout_ms"] as? Int ?? 1800))
    }

    static func canonical(_ bundles: [String]) -> [String] {
        var seen = Set<String>()
        return bundles.map { $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() }
            .filter { !$0.isEmpty && $0.count <= 256 && seen.insert($0).inserted }
    }

    var endpoint: String {
        var url = base.trimmingCharacters(in: .whitespacesAndNewlines)
        while url.hasSuffix("/") { url.removeLast() }
        return url
    }

    var usesLocalQwen: Bool {
        provider == "openai" && model == Self.localQwenModel && endpoint == Self.localQwenURL
    }

    func save() throws {
        var data = Files.dictionary("config.json")
        data.merge(["language": language, "microphone": microphone, "appearance": appearance,
                    "trigger_key": triggerKey, "trigger": dual ? "dual" : "tap",
                    "tail_seconds": tail, "silence_ms": silence,
                    "ocr_lines": lines, "mute": mute, "sound": sound, "sound_volume": soundVolume, "provider": provider,
                    "polish_level": polishLevel, "app_style": appStyle,
                    "fast_path": fastPath, "learn_fillers": learnFillers,
                    "model": model, "base_url": endpoint, "vocabulary": vocabulary,
                    "paste_apps": Preferences.canonical(pasteApps),
                    "timeout_ms": timeout]) { _, new in new }
        try Files.store(data, "config.json")
    }
}

enum PolishPreset: CaseIterable {
    case deepseek, gemini, gemini3, localQwen, custom, off

    init(_ prefs: Preferences) {
        switch prefs.provider {
        case "off": self = .off
        case "gemini": self = prefs.model.hasPrefix("gemini-3") ? .gemini3 : .gemini
        default:
            if prefs.usesLocalQwen { self = .localQwen }
            else if prefs.endpoint == "https://api.deepseek.com/v1" && prefs.model == "deepseek-flash" {
                self = .deepseek
            } else { self = .custom }
        }
    }

    func apply(to prefs: inout Preferences) {
        switch self {
        case .off:
            prefs.provider = "off"
        case .deepseek:
            prefs.provider = "openai"
            prefs.model = "deepseek-flash"
            prefs.base = "https://api.deepseek.com/v1"
        case .gemini, .gemini3:
            prefs.provider = "gemini"
            prefs.model = self == .gemini ? "gemini-2.5-flash-lite" : "gemini-3.5-flash-lite"
            prefs.base = "https://generativelanguage.googleapis.com/v1beta"
        case .localQwen:
            prefs.provider = "openai"
            prefs.model = Preferences.localQwenModel
            prefs.base = Preferences.localQwenURL
        case .custom:
            prefs.provider = "openai"
            prefs.model = ""
            prefs.base = "https://api.openai.com/v1"
        }
    }
}

// Keep only endpoint names in view state. A new secret is scoped to the endpoint
// shown when it was entered and never copied into another preset or local Qwen.
struct ModelKeyChanges {
    private let saved = Set(Files.dictionary("keys.json").keys)
    private var removed = Set<String>()
    private var draft: (endpoint: String, key: String)?

    func hasKey(_ endpoint: String) -> Bool { saved.contains(endpoint) && !removed.contains(endpoint) }
    func value(_ endpoint: String) -> String { draft?.endpoint == endpoint ? draft?.key ?? "" : "" }
    mutating func clearDraft() { draft = nil }
    mutating func enter(_ key: String, for endpoint: String) { draft = (endpoint, key) }
    mutating func remove(_ endpoint: String) {
        removed.insert(endpoint)
        if draft?.endpoint == endpoint { clearDraft() }
    }

    func save(for prefs: Preferences) throws {
        let key = prefs.provider == "off" || prefs.usesLocalQwen
            ? "" : value(prefs.endpoint).trimmingCharacters(in: .whitespacesAndNewlines)
        guard !key.isEmpty || !removed.isEmpty else { return }
        var stored = Files.dictionary("keys.json")
        for endpoint in removed { stored[endpoint] = nil }
        if !key.isEmpty { stored[prefs.endpoint] = key }
        try Files.store(stored, "keys.json")
    }
}
