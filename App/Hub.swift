import AppKit
import SwiftUI

enum HubPage: String, CaseIterable {
    case overview, activity, lexicon
    var title: String {
        switch self {
        case .overview: return L("首页", "Home")
        case .activity: return L("历史记录", "History")
        case .lexicon: return L("词典", "Dictionary")
        }
    }
    var glyph: String {
        switch self {
        case .overview: return "house"
        case .activity: return "clock.arrow.circlepath"
        case .lexicon: return "book.closed"
        }
    }
}

struct LearningNotes {
    let words, fillers: [String]
    private let rawPreferences, rawTips: [String]
    var preferences: [String] { rawPreferences.map(L10n.note) }
    var tips: [String] { rawTips.map(L10n.note) }
    let corrections: [String: String]
    let updated: Date?
    let samples, edits: Int
    init(_ data: [String: Any]) {
        words = data["hotwords"] as? [String] ?? []
        fillers = data["fillers"] as? [String] ?? []
        corrections = data["corrections"] as? [String: String] ?? [:]
        rawPreferences = data["preferences"] as? [String] ?? []
        rawTips = data["suggestions"] as? [String] ?? []
        updated = (data["updated"] as? Double).map(Date.init(timeIntervalSince1970:))
        samples = data["samples"] as? Int ?? 0
        edits = data["edits"] as? Int ?? 0
    }
}

// Created lazily only while the user is browsing the app. No database or
// audio device enumeration is on the Fn or menu-open path.
final class HubModel: ObservableObject {
    @Published var page = HubPage.overview
    @Published var options = false
    var optionTab: OptionsTab = .general
    @Published var newWord = false
    @Published var prefs: Preferences
    @Published var online = false
    @Published var cloud = false
    @Published var ready = false
    @Published var devices = [MicSource]()
    @Published var mic = ""
    @Published var notes = LearningNotes([:])
    @Published var summary = DictationSummary()
    @Published var unavailable = false
    @Published var revision = 0
    @Published var hint = ""
    private var hideHint: DispatchWorkItem?
    private var loadID = 0
    let store: LibraryStore
    let queue = DispatchQueue(label: "local.flowtype.library", qos: .userInitiated)
    var applied: (Preferences) -> Void = { _ in }
    var preview: (Double) -> Void = { _ in }
    var level: () -> Float? = { nil }
    var metering: (Bool) -> Void = { _ in }

    init(_ initial: Preferences, url: URL = Files.url("history.sqlite3")) {
        prefs = initial
        store = LibraryStore(url: url)
    }
    var primary: String { prefs.triggerKey == "option" ? L("左 ⌥", "Left ⌥") : "Fn" }
    var scheme: ColorScheme? {
        switch prefs.appearance {
        case "light": return .light
        case "dark": return .dark
        default: return nil
        }
    }
    func setup(_ destination: OptionsTab = .general) {
        optionTab = destination
        options = true
    }
    func alert(_ text: String) {
        hideHint?.cancel()
        hint = text
        let job = DispatchWorkItem { [weak self] in self?.hint = "" }
        hideHint = job
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.6, execute: job)
    }
    func copy(_ text: String) {
        NSPasteboard.general.clearContents()
        alert(NSPasteboard.general.setString(text, forType: .string)
              ? L("已复制到剪贴板", "Copied to clipboard") : L("未能复制", "Couldn’t copy"))
    }
    func refresh() {
        loadID += 1
        let id = loadID
        revision += 1
        queue.async { [weak self, store] in
            let stats = try? store.summary()
            let notes = LearningNotes(Files.dictionary("memory.json"))
            DispatchQueue.main.async { [weak self] in
                guard let self, id == self.loadID else { return }
                self.notes = notes
                self.unavailable = stats == nil
                if let stats { self.summary = stats }
            }
        }
    }
    func scanInputs() {
        #if !FLOWTYPE_PREVIEW
        queue.async { [weak self] in
            let result = AudioCapture.inputs()
            DispatchQueue.main.async { [weak self] in self?.devices = result }
        }
        #endif
    }
    func commit(_ value: Preferences) throws {
        try value.save()
        L10n.apply(value.language)
        prefs = value
        applied(value)
    }
    func changeVocabulary(_ words: [String]) throws {
        var value = prefs
        value.vocabulary = words
        try commit(value)
    }
}

struct Keycaps: View {
    let keys: [String]
    @Environment(\.colorScheme) var scheme
    private func spokenName(_ key: String) -> String {
        switch key {
        case "⌃": return "Control"
        case "⌘": return "Command"
        case "Esc": return "Escape"
        case "左 ⌥", "Left ⌥": return L("左 Option", "Left Option")
        default: return key
        }
    }
    var body: some View {
        HStack(spacing: 5) {
            ForEach(keys, id: \.self) { key in
                Text(key).font(.system(size: 13, weight: .medium))
                    .padding(.horizontal, 7).frame(minWidth: 25, minHeight: 24)
                    .background(scheme == .dark ? Color.white.opacity(0.10) : .white, in: RoundedRectangle(cornerRadius: 5))
                    .overlay(RoundedRectangle(cornerRadius: 5).stroke(.primary.opacity(0.09), lineWidth: 1))
                    .shadow(color: .black.opacity(0.045), radius: 1, y: 1)
            }
        }.fixedSize()
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(keys.map(spokenName).joined(separator: L(" 加 ", " plus ")))
    }
}

extension Color {
    static let flowBlue = Color(red: 0.13, green: 0.37, blue: 0.97)
    static let paper = Color(nsColor: .textBackgroundColor)
    static let panelTint = Color.primary.opacity(0.034)
}

struct SideButton: View {
    var name: String
    var glyph: String
    var selected = false
    var action: () -> Void
    @State private var hovered = false
    var body: some View {
        Button(action: action) {
            HStack(spacing: 11) {
                Image(systemName: glyph).font(.system(size: 14)).frame(width: 17)
                Text(name).font(.system(size: 14, weight: selected ? .medium : .regular))
                    .lineLimit(1).minimumScaleFactor(0.85)
                Spacer()
            }.padding(.horizontal, 12).frame(height: 37)
                .foregroundStyle(Color.primary.opacity(selected ? 1 : 0.82))
                .background(Color.primary.opacity(selected ? 0.075 : hovered ? 0.04 : 0),
                            in: RoundedRectangle(cornerRadius: 8))
                .contentShape(Rectangle())
        }.buttonStyle(.plain).onHover { hovered = $0 }
            .accessibilityLabel(name)
            .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

struct HubView: View {
    @ObservedObject var model: HubModel
    private var status: String {
        if !model.online { return L("等待识别服务", "Waiting for service") }
        if !model.ready { return L("等待设备或权限", "Check device or access") }
        return model.cloud && model.prefs.polishLevel != "raw" ? L("听写与润色", "Dictation & polish") : L("本地听写", "Local dictation")
    }
    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 7) {
                Image(systemName: "waveform").font(.system(size: 20, weight: .bold))
                    .accessibilityHidden(true)
                Text("FlowType").font(.system(size: 19, weight: .bold, design: .rounded))
                Spacer()
            }.padding(.leading, 9).padding(.bottom, 17)
            ForEach(HubPage.allCases, id: \.self) { page in
                SideButton(name: page.title, glyph: page.glyph, selected: page == model.page) {
                    model.page = page
                }
            }
            Spacer()
            HStack(spacing: 8) {
                Circle().fill(model.online && model.ready ? .green : .orange).frame(width: 7, height: 7)
                    .accessibilityHidden(true)
                Text(status).font(.system(size: 12)).foregroundStyle(.secondary)
                    .lineLimit(2).fixedSize(horizontal: false, vertical: true)
            }.padding([.leading, .bottom], 12)
            Divider().padding(.horizontal, 7).padding(.bottom, 7)
            SideButton(name: L("设置", "Settings"), glyph: "gearshape") { model.setup() }
                .keyboardShortcut(",", modifiers: .command)
        }.padding(.horizontal, 12).padding(.top, 51).padding(.bottom, 15)
            .frame(width: 190).background(Color.panelTint, in: RoundedRectangle(cornerRadius: 18))
            .padding([.leading, .vertical], 7)
    }
    var body: some View {
        HStack(spacing: 0) {
            sidebar
            ZStack {
                switch model.page {
                case .overview: Overview(model: model)
                case .activity: ActivityPage(model: model)
                case .lexicon: LexiconPage(model: model)
                }
            }.frame(maxWidth: .infinity, maxHeight: .infinity)
        }.background(Color.paper).ignoresSafeArea()
            .overlay(alignment: .bottom) {
                if !model.hint.isEmpty {
                    Text(model.hint).font(.system(size: 13, weight: .medium))
                        .padding(.horizontal, 17).padding(.vertical, 9)
                        .foregroundStyle(.white).background(.black.opacity(0.86), in: Capsule())
                        .padding(.bottom, 22).allowsHitTesting(false)
                }
            }
            .sheet(isPresented: $model.options) {
                OptionsView(model: model)
            }
            .sheet(isPresented: $model.newWord) { AddWords(model: model) }
            .environment(\.locale, L10n.locale)
            .tint(.flowBlue)
            .preferredColorScheme(model.scheme)
    }
}

// The edit menu handles text-field shortcuts. The hub owns page navigation.
final class HubWindow: NSWindow {
    var route: ((HubPage) -> Void)?
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        let flags = event.modifierFlags.intersection([.command, .option, .control, .shift])
        if flags == .command, let key = event.charactersIgnoringModifiers?.lowercased() {
            if key == "w" { performClose(nil); return true }
            if let index = Int(key), (1...3).contains(index) {
                route?(HubPage.allCases[index - 1])
                return true
            }
        }
        return super.performKeyEquivalent(with: event)
    }
}
