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
    func save() throws {
        var data = Files.dictionary("config.json")
        data.merge(["language": language, "microphone": microphone, "appearance": appearance,
                    "trigger_key": triggerKey, "trigger": dual ? "dual" : "tap",
                    "tail_seconds": tail, "silence_ms": silence,
                    "ocr_lines": lines, "mute": mute, "sound": sound, "sound_volume": soundVolume, "provider": provider,
                    "model": model, "base_url": endpoint, "vocabulary": vocabulary,
                    "paste_apps": Preferences.canonical(pasteApps),
                    "timeout_ms": timeout]) { _, new in new }
        try Files.store(data, "config.json")
    }
}
