import SwiftUI
import UniformTypeIdentifiers

private extension PolishPreset {
    var title: String {
        switch self {
        case .deepseek: return "DeepSeek Flash"
        case .gemini: return "Gemini 2.5 Flash Lite"
        case .gemini3: return "Gemini 3.5 Flash Lite"
        case .localQwen: return L("本地 Qwen3（实验性）", "Local Qwen3 (experimental)")
        case .custom: return L("OpenAI 兼容接口", "OpenAI-compatible API")
        case .off: return L("仅本地转写", "Local transcription only")
        }
    }
}

private struct MicrophoneMeter: View {
    let level: () -> Float?
    var body: some View {
        TimelineView(.periodic(from: .now, by: 0.075)) { _ in
            if let value = level() {
                HStack(spacing: 3) {
                    ForEach(0..<14, id: \.self) { i in
                        Capsule().fill(Float(i) < value * 14 ? Color.flowBlue : Color.secondary.opacity(0.19))
                            .frame(width: 4, height: 13)
                    }
                }
                .animation(.linear(duration: 0.07), value: value)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(L("麦克风输入电平", "Microphone input level"))
                .accessibilityValue("\(Int(value * 100))%")
            } else {
                Text(L("麦克风未就绪", "Microphone not ready")).foregroundStyle(.secondary).font(.caption)
            }
        }
    }
}


enum OptionsTab: String, CaseIterable {
    case general = "设置", audio = "音频", recognition = "识别与润色", personal = "个性化"
    var title: String {
        switch self {
        case .general: return L(rawValue, "Settings")
        case .audio: return L(rawValue, "Audio")
        case .recognition: return L(rawValue, "Speech & polish")
        case .personal: return L(rawValue, "Personalization")
        }
    }
    var glyph: String {
        switch self {
        case .general: return "gearshape"
        case .audio: return "mic"
        case .recognition: return "wand.and.stars"
        case .personal: return "signature"
        }
    }
}

struct OptionsView: View {
    @ObservedObject var model: HubModel
    @State private var tab: OptionsTab
    @State private var prefs: Preferences
    @State private var selection: PolishPreset
    @State private var word = ""
    @State private var error = ""
    @State private var keyChanges = ModelKeyChanges()
    @State private var advanced = false
    private static var singleFnDisabled: Bool {
        (CFPreferencesCopyAppValue("AppleFnUsageType" as CFString, "com.apple.HIToolbox" as CFString) as? Int) == 0
    }
    @State private var globeDisabled = OptionsView.singleFnDisabled
    init(model: HubModel) {
        self.model = model
        _tab = State(initialValue: model.optionTab)
        let initial = model.prefs
        _prefs = State(initialValue: initial)
        _selection = State(initialValue: PolishPreset(initial))
    }
    private var trigger: String { prefs.triggerKey == "option" ? L("左 ⌥", "Left ⌥") : "Fn" }
    private var triggerName: String { prefs.triggerKey == "option" ? L("左 Option", "Left Option") : "Fn" }
    private var controlWidth: CGFloat { L10n.english ? 222 : 205 }
    private func block<Content: View>(_ title: String, _ symbol: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            Label(title, systemImage: symbol).font(.system(size: 15, weight: .semibold)).foregroundStyle(.secondary)
                .accessibilityAddTraits(.isHeader)
            Divider()
            content()
        }
    }
    private func row<Content: View>(_ title: String, _ note: String, @ViewBuilder control: () -> Content) -> some View {
        HStack(alignment: .center, spacing: L10n.english ? 12 : 20) {
            VStack(alignment: .leading, spacing: 6) {
                Text(title).font(.system(size: 14, weight: .medium)).fixedSize(horizontal: false, vertical: true)
                if !note.isEmpty {
                    Text(note).font(.system(size: 13)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
            }.accessibilityElement(children: .combine)
            Spacer(minLength: 0)
            control().labelsHidden()
        }.frame(minHeight: 35)
    }

    private var general: some View {
        VStack(alignment: .leading, spacing: 21) {
            block(L("常规", "General"), "circle.lefthalf.filled") {
                row(L("界面语言", "App language"), L("保存后生效。", "Takes effect when you save.")) {
                    Picker(L("界面语言", "App language"), selection: $prefs.language) {
                        Text(L("跟随系统", "System default")).tag("system")
                        Text(verbatim: "简体中文").tag("zh-Hans")
                        Text(verbatim: "English").tag("en")
                    }.frame(width: controlWidth)
                }
                row(L("外观", "Appearance"), L("语音条始终使用深色。", "The dictation bar always stays dark.")) {
                    Picker(L("外观", "Appearance"), selection: $prefs.appearance) {
                        Text(L("跟随系统", "System default")).tag("system")
                        Text(L("浅色", "Light")).tag("light")
                        Text(L("深色", "Dark")).tag("dark")
                    }.frame(width: controlWidth)
                }
                row(L("快捷加词", "Add a term"), L("保存后可在词典里查看。", "Saved terms appear in your dictionary.")) {
                    TextField(L("人名、产品或术语", "Name, product or term"), text: $word)
                        .textFieldStyle(.roundedBorder).frame(width: controlWidth)
                        .accessibilityLabel(L("快捷加词", "Add a term"))
                }
            }
            block(L("快捷键", "Shortcuts"), "keyboard") {
                row(L("语音输入", "Dictation"), L("轻按一次开始，再按一次结束。", "Tap once to start and again to stop.")) {
                    Menu {
                        Button(L("Fn / 地球键", "Fn / Globe")) { prefs.triggerKey = "fn" }
                        Button(L("左 Option", "Left Option")) { prefs.triggerKey = "option" }
                    } label: {
                        HStack {
                            Keycaps(keys: [trigger])
                            Spacer()
                            Image(systemName: "chevron.down").font(.caption).accessibilityHidden(true)
                        }
                        .padding(6).frame(width: controlWidth)
                        .overlay(RoundedRectangle(cornerRadius: 9).stroke(.primary.opacity(0.14)))
                        .contentShape(Rectangle())
                    }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                        .accessibilityLabel(L("语音输入快捷键", "Dictation shortcut")).accessibilityValue(triggerName)
                }
                row(L("触发方式", "Trigger mode"), prefs.dual
                    ? L("也可以按住说话，松手结束。", "You can also hold to talk and release to stop.")
                    : L("长按和普通组合键不会开始录音。", "Holding the key or using a shortcut won’t start dictation.")) {
                    Picker(L("触发方式", "Trigger mode"), selection: $prefs.dual) {
                        Text(L("轻按开关", "Tap to toggle")).tag(false)
                        Text(L("轻按 + 长按", "Tap or hold")).tag(true)
                    }.pickerStyle(.segmented).frame(width: controlWidth)
                }
                row(L("翻译", "Translate"), L("说中文，输入英文。需配置润色模型。",
                                            "Speak Chinese to type in English. Requires a polishing model.")) {
                    Keycaps(keys: [trigger, L("左 Shift", "Left Shift")])
                        .accessibilityElement(children: .ignore)
                        .accessibilityLabel(L("\(triggerName) 加左 Shift", "\(triggerName) and Left Shift"))
                }
                row(L("取消", "Cancel"), L("录音或处理中均可取消。", "Cancel while recording or processing.")) {
                    Keycaps(keys: ["Esc"]).accessibilityElement(children: .ignore)
                        .accessibilityLabel(L("退出键", "Escape"))
                }
                row(L("重贴上次结果", "Paste last result"), L("将最近的转写输入到光标处。",
                                                         "Insert your last transcript at the cursor.")) {
                    Keycaps(keys: ["⌃", "⌘", "V"]).accessibilityElement(children: .ignore)
                        .accessibilityLabel(L("Control 加 Command 加 V", "Control Command V"))
                }
                if prefs.triggerKey == "fn" { globeHint }
            }
            block(L("粘贴目标", "Paste targets"), "arrow.right.doc.on.clipboard") {
                row(L("允许直接粘贴的 app", "Apps allowed to receive a paste"),
                    L("终端一类的 app 不提供可编辑的文本框，FlowType 默认只复制到剪贴板。常见聊天 app 已内置支持。",
                      "Terminals and similar apps expose no editable text field, so FlowType only copies. Common chat apps are already supported.")) {
                    Button(L("添加 app…", "Add App…")) { chooseApps() }
                }
                ForEach(prefs.pasteApps, id: \.self) { bundle in
                    pasteAppRow(bundle)
                }
                if !prefs.pasteApps.isEmpty {
                    Text(L("这些 app 会直接收到粘贴指令，但 FlowType 无法读回确认，因此不会记录编辑和学习结果。",
                           "These apps receive the paste directly. FlowType cannot read back a confirmation, so edits there are not tracked or learned from."))
                        .font(.system(size: 12)).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private func pasteAppRow(_ bundle: String) -> some View {
        let name = Self.appName(bundle)
        return HStack(spacing: 8) {
            Text(name).font(.system(size: 13, weight: .medium))
            Text(bundle).font(.system(size: 11)).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
            Spacer(minLength: 0)
            Button {
                prefs.pasteApps.removeAll { $0 == bundle }
            } label: {
                Image(systemName: "minus.circle")
            }
            .buttonStyle(.borderless)
            .help(L("移除", "Remove"))
            .accessibilityLabel(L("移除 \(name)", "Remove \(name)"))
        }.frame(minHeight: 24)
    }

    private static func appName(_ bundle: String) -> String {
        guard let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundle) else { return bundle }
        return FileManager.default.displayName(atPath: url.path)
    }

    private func chooseApps() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.application]
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        panel.directoryURL = URL(fileURLWithPath: "/Applications")
        panel.prompt = L("添加", "Add")
        panel.message = L("选择可以直接接收粘贴的 app。", "Choose apps that may receive a paste directly.")
        guard panel.runModal() == .OK, !panel.urls.isEmpty else { return }
        let added = panel.urls.compactMap { Bundle(url: $0)?.bundleIdentifier }
        prefs.pasteApps = Preferences.canonical(prefs.pasteApps + added)
        error = added.count == panel.urls.count ? ""
            : L("有 app 读不到 bundle id，已跳过。", "Skipped an app with no readable bundle identifier.")
    }

    private var globeHint: some View {
        HStack(spacing: 8) {
            Image(systemName: "globe").accessibilityHidden(true)
            Text(globeDisabled
                 ? L("单按 Fn 保持当前输入法。", "Tapping Fn keeps your current input source.")
                 : L("如按 Fn 会切换输入法，请将地球键设为“不执行任何操作”。",
                     "If Fn switches input sources, set the Globe key to “Do Nothing”."))
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            Button(L("键盘设置", "Keyboard Settings")) {
                if let url = URL(string: "x-apple.systempreferences:com.apple.Keyboard-Settings.extension") {
                    NSWorkspace.shared.open(url)
                }
            }.buttonStyle(.link).fixedSize()
        }.font(.system(size: 12)).foregroundStyle(.secondary)
            .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
                globeDisabled = Self.singleFnDisabled
            }
    }

    private var audio: some View {
        VStack(alignment: .leading, spacing: 31) {
            block(L("输入设备", "Input device"), "mic") {
                row(L("麦克风", "Microphone"), L("设备断开时自动使用系统默认输入。",
                                                "If this device disconnects, FlowType uses the system default.")) {
                    HStack(spacing: 8) {
                        Picker(L("麦克风", "Microphone"), selection: $prefs.microphone) {
                            Text(L("自动检测", "System default")).tag("")
                            if !prefs.microphone.isEmpty && !model.devices.contains(where: { $0.id == prefs.microphone }) {
                                Text(L("设备未连接", "Device disconnected")).tag(prefs.microphone)
                            }
                            ForEach(model.devices) { input in Text(input.name).tag(input.id) }
                        }.frame(width: controlWidth)
                        Button { model.scanInputs() } label: { Image(systemName: "arrow.clockwise") }
                            .buttonStyle(.plain)
                            .help(L("刷新设备列表", "Refresh devices"))
                            .accessibilityLabel(L("刷新设备列表", "Refresh devices"))
                    }
                }
                row(L("当前输入", "Current input"), model.mic.isEmpty
                    ? L("待机 · 仅听写时开启", "Idle · Only active during dictation") : model.mic) {
                    // Mount the meter only while dictation already has an input device.
                    if !model.mic.isEmpty {
                        MicrophoneMeter(level: model.level)
                            .onAppear { model.metering(true) }
                            .onDisappear { model.metering(false) }
                    }
                }
            }
            block(L("声音", "Sound"), "speaker.wave.2") {
                row(L("交互声音", "Recording sounds"), L("为开始和结束录音播放两种短音。",
                                                     "Play distinct sounds when recording starts and stops.")) {
                    Toggle(L("交互声音", "Recording sounds"), isOn: $prefs.sound)
                }
                if prefs.sound {
                    HStack(spacing: 13) {
                        Image(systemName: "speaker.wave.1").foregroundStyle(.secondary).accessibilityHidden(true)
                        Slider(value: $prefs.soundVolume, in: 0.1...1)
                            .accessibilityLabel(L("提示音音量", "Recording sound volume"))
                            .accessibilityValue("\(Int((prefs.soundVolume * 100).rounded()))%")
                        Text("\(Int((prefs.soundVolume * 100).rounded()))%")
                            .monospacedDigit().frame(width: 44).accessibilityHidden(true)
                        Button { model.preview(prefs.soundVolume) } label: {
                            Label(L("试听", "Preview"), systemImage: "play.fill")
                        }.help(L("依次播放开始和结束提示音", "Play the start and stop sounds"))
                    }
                }
                row(L("语音输入时静音", "Mute other audio"), L("在支持的设备上暂时静音，结束后恢复。",
                                                         "Temporarily mute supported devices and restore sound when dictation ends.")) {
                    Toggle(L("语音输入时静音", "Mute other audio during dictation"), isOn: $prefs.mute)
                }
            }
        }.onAppear { model.scanInputs() }
    }

    private var recognition: some View {
        VStack(alignment: .leading, spacing: 20) {
            block(L("听写", "Dictation"), "waveform") {
                row(L("本地识别", "On-device recognition"), L("音频留在本机，支持中英混说。",
                                                           "Mix Chinese and English. Audio stays on your Mac.")) {
                    Text("Qwen3-ASR · 1.7B · 8bit").foregroundStyle(.secondary).fixedSize()
                }
                row(L("润色程度", "Polishing level"), L10n.polishHint(prefs.polishLevel)) {
                    Picker(L("润色程度", "Polishing level"), selection: $prefs.polishLevel) {
                        ForEach(Preferences.polishLevels, id: \.self) { level in
                            Text(L10n.polishTitle(level)).tag(level)
                        }
                    }.pickerStyle(.segmented).frame(width: L10n.english ? 255 : controlWidth)
                }
                row(L("按应用调整风格", "Match the app"),
                    L("根据聊天、编程、邮件或通用场景调整措辞，不自动翻译。",
                      "Adapt to chat, coding, email or general writing. Never translate automatically.")) {
                    Toggle(L("按应用调整风格", "Match the app"), isOn: $prefs.appStyle)
                }.disabled(prefs.polishLevel == "raw")
                if prefs.polishLevel == "natural" {
                    row(L("短句加速", "Faster short phrases"),
                        L("简单短句在本机直接整理，跳过润色模型。",
                          "Handle simple phrases locally without waiting for the polishing model.")) {
                        Toggle(L("短句加速", "Faster short phrases"), isOn: $prefs.fastPath)
                    }
                }
            }
            modelOptions
            advancedOptions
        }
    }

    private var modelOptions: some View {
        let picker = Binding<PolishPreset>(get: { selection }, set: { choice in
            guard choice != selection else { return }
            keyChanges.clearDraft()
            choice.apply(to: &prefs)
            selection = choice
        })
        return block(L("润色与翻译", "Polishing & translation"), "wand.and.stars") {
            row(L("润色模型", "Polishing model"), selection == .off
                ? L("自然和精简档仍按本机规则清理，原样档不改写。此模式不翻译。",
                    "Natural and Concise still apply local cleanup rules. Verbatim makes no edits. Translation is off.")
                : L("翻译不可用时保留原稿。", "If translation is unavailable, you get the original transcript.")) {
                Picker(L("润色模型", "Polishing model"), selection: picker) {
                    ForEach(PolishPreset.allCases, id: \.self) { Text($0.title).tag($0) }
                }.frame(width: controlWidth)
            }
            if selection == .custom {
                TextField(L("接口地址（HTTPS 或本机）", "Endpoint (HTTPS or localhost)"),
                          text: Binding(get: { prefs.base }, set: { address in
                    if address != prefs.base { keyChanges.clearDraft() }
                    prefs.base = address
                }))
                TextField(L("模型名称", "Model name"), text: $prefs.model)
            }
            if prefs.usesLocalQwen {
                VStack(alignment: .leading, spacing: 5) {
                    Text(L("无需密钥。首次在项目目录下载 1.7B 模型，保存后自动加载。加载时先使用本地规则。",
                           "Run setup once in the project folder. Save to load the 1.7B model automatically. Local rules apply while it loads."))
                    Text(verbatim: "bash Scripts/local-model.sh setup")
                        .font(.system(size: 12, design: .monospaced))
                        .textSelection(.enabled)
                }.font(.system(size: 12)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            } else if selection != .off {
                modelKeyField
                Text(L("模型只接收文字，可能包含转写、光标前文、应用与标题、近期记录及匹配术语。选择“仅本地转写”可停用外部请求。",
                       "The model may receive your transcript, preceding text, app name, window title, recent transcripts and matching terms. Choose “Local transcription only” to disable external requests."))
                    .font(.system(size: 12)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }.textFieldStyle(.roundedBorder)
    }

    private var modelKeyField: some View {
        let endpoint = prefs.endpoint
        let saved = keyChanges.hasKey(endpoint)
        let local = ["127.0.0.1", "localhost"].contains(URL(string: endpoint)?.host ?? "")
        let prompt = saved ? L("已保存 · 输入以更换", "Saved · Enter a new key to replace it")
            : local ? L("本机服务可留空", "Optional for local servers")
            : L("留空使用本地处理", "Leave blank for on-device processing")
        let binding = Binding(get: { keyChanges.value(endpoint) }, set: { keyChanges.enter($0, for: endpoint) })
        return HStack {
            Text(L("API 密钥", "API key"))
            SecureField(L("API 密钥", "API key"), text: binding, prompt: Text(prompt)).id(endpoint)
            if saved {
                Button(L("移除", "Remove")) { keyChanges.remove(endpoint) }
                    .accessibilityLabel(L("移除密钥", "Remove API key"))
            }
        }
    }

    private var advancedOptions: some View {
        let lineCount = L("最下方 \(prefs.lines) 行", prefs.lines == 1 ? "Last line" : "Last \(prefs.lines) lines")
        let tail = String(format: L("%.2f 秒", "%.2f s"), locale: L10n.locale, prefs.tail)
        return DisclosureGroup(L("收尾与聊天区识别", "End of speech & chat recognition"), isExpanded: $advanced) {
            VStack(spacing: 14) {
                Stepper(value: $prefs.tail, in: 0...3, step: 0.05) {
                    HStack { Text(L("尾音上限", "Maximum time after stopping")); Spacer(); Text(tail).monospacedDigit() }
                }
                Stepper(value: $prefs.silence, in: 0...1000, step: 10) {
                    HStack { Text(L("静音收尾", "Stop after silence")); Spacer(); Text("\(prefs.silence) ms").monospacedDigit() }
                }
                Stepper(value: $prefs.lines, in: 0...20) {
                    HStack {
                        Text(L("聊天区 OCR", "Chat text recognition (OCR)"))
                        Spacer()
                        Text(prefs.lines == 0 ? L("关闭", "Off") : lineCount)
                    }
                }
                Text(L("仅在启用润色且已授权屏幕录制时，读取微信、飞书等聊天区的术语。截图不保存、不上传，只将匹配词用于润色。设为 0 关闭。",
                       "With polishing enabled and Screen Recording permission, FlowType can read terms from chats in apps like WeChat and Lark. Screenshots are never saved or uploaded. Only matching terms are used for polishing. Set this to 0 to turn it off."))
                    .font(.system(size: 12)).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }.padding(.top, 14)
        }
    }

    private var personal: some View {
        let n = model.notes
        let samples = n.samples == 1 ? "1 entry" : "\(n.samples) entries"
        let edits = n.edits == 1 ? "1 edit" : "\(n.edits) edits"
        return VStack(alignment: .leading, spacing: 26) {
            block(L("最近 7 天", "Last 7 days"), "clock.arrow.circlepath") {
                row(L("本地复盘", "On-device review"), L("每天 03:15 根据重复改写和使用频率更新。",
                                                       "Updates at 3:15 AM daily based on recurring edits and usage.")) {
                    Text(L("\(n.samples) 条记录  ·  \(n.edits) 条改写", "\(samples)  ·  \(edits)")).monospacedDigit()
                }
                if let date = n.updated {
                    HStack {
                        Text(L("上次更新", "Last updated"))
                        Spacer()
                        Text(date, format: .dateTime.month().day().hour().minute())
                    }.foregroundStyle(.secondary)
                }
            }
            block(L("个人口头禅", "Filler words"), "text.bubble") {
                row(L("学习口头禅", "Learn filler words"),
                    L("从你反复删去的口头禅中学习，润色时结合语境处理。",
                      "Learn which fillers you often delete and remove them when appropriate.")) {
                    Toggle(L("学习口头禅", "Learn filler words"), isOn: $prefs.learnFillers)
                }
                if !n.fillers.isEmpty {
                    HStack(alignment: .firstTextBaseline, spacing: 12) {
                        Text(L("已学习", "Learned")).foregroundStyle(.secondary).fixedSize()
                        Text(n.fillers.joined(separator: "  ·  ")).lineSpacing(5)
                            .fixedSize(horizontal: false, vertical: true)
                    }.accessibilityElement(children: .combine)
                }
            }
            block(L("常见纠错", "Common corrections"), "character.book.closed") {
                if n.corrections.isEmpty {
                    Text(L("出现多次一致的修改后，会在这里显示。",
                           "Corrections appear here after you make the same edit several times."))
                        .foregroundStyle(.secondary)
                }
                ForEach(n.corrections.keys.sorted(), id: \.self) { key in
                    let replacement = n.corrections[key] ?? ""
                    HStack {
                        Text(key).foregroundStyle(.secondary)
                        Image(systemName: "arrow.right")
                        Text(replacement)
                    }.accessibilityElement(children: .ignore)
                        .accessibilityLabel(L("把 \(key) 更正为 \(replacement)", "Replace \(key) with \(replacement)"))
                }
            }
            block(L("表达偏好", "Writing preferences"), "signature") {
                Text(n.preferences.isEmpty ? L("等待更多改写样本", "Waiting for more edits")
                     : n.preferences.joined(separator: "  ·  ")).foregroundStyle(.secondary)
            }
            block(L("近期热词", "Recent terms"), "book.closed") {
                Text(n.words.isEmpty ? L("重复使用的词语会自动加入识别提示。",
                                         "Frequently used terms help improve recognition.")
                     : n.words.joined(separator: "  ·  "))
                    .foregroundStyle(.secondary).lineSpacing(6)
            }
            if !n.tips.isEmpty {
                block(L("调优建议", "Suggested adjustments"), "slider.horizontal.3") {
                    ForEach(n.tips, id: \.self) { Text($0) }
                }
            }
        }
    }
    var body: some View {
        HStack(spacing: 0) {
            VStack(spacing: 3) {
                ForEach(OptionsTab.allCases, id: \.self) { entry in
                    SideButton(name: entry.title, glyph: entry.glyph, selected: tab == entry) { tab = entry }
                        .accessibilityLabel(entry.title)
                }
                Spacer()
            }.padding(.vertical, 19).padding(.horizontal, 12)
                .frame(width: L10n.english ? 205 : 178).background(Color.panelTint)
            VStack(spacing: 0) {
                HStack {
                    Text(tab.title).font(.system(size: 23, weight: .bold)).accessibilityAddTraits(.isHeader)
                    Spacer()
                    Button { model.options = false } label: { Image(systemName: "xmark").frame(width: 22, height: 22) }
                        .buttonStyle(.plain).accessibilityLabel(L("取消更改并关闭", "Discard changes and close"))
                        .keyboardShortcut(.cancelAction)
                }.padding(.leading, 32).padding(.trailing, 17).padding(.top, 22)
                ScrollView {
                    Group {
                        switch tab {
                        case .general: general
                        case .audio: audio
                        case .recognition: recognition
                        case .personal: personal
                        }
                    }.frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 32).padding(.vertical, 25)
                }.id(tab)
                Divider()
                HStack {
                    if !error.isEmpty { Text(error).font(.caption).foregroundStyle(.red).lineLimit(2) }
                    Spacer()
                    Button(L("取消", "Cancel")) { model.options = false }.fixedSize()
                    Button(L("保存", "Save"), action: save).keyboardShortcut(.defaultAction)
                        .buttonStyle(.borderedProminent).fixedSize()
                }.padding(.horizontal, 24).padding(.vertical, 14)
            }
        }.frame(width: min(L10n.english ? 900 : 855, (NSScreen.main?.visibleFrame.width ?? 1200) - 70),
                height: min(680, (NSScreen.main?.visibleFrame.height ?? 900) - 90))
            .environment(\.locale, L10n.locale)
            .toggleStyle(.switch).background(Color.paper)
    }
    private func save() {
        if !word.isEmpty {
            do {
                prefs.vocabulary = TermList.merge(try TermList.parse(word), into: prefs.vocabulary)
            } catch {
                tab = .general
                self.error = error.localizedDescription
                return
            }
        }
        do {
            if selection != .off {
                let url = URL(string: prefs.endpoint)
                guard !prefs.model.trimmingCharacters(in: .whitespaces).isEmpty,
                      let host = url?.host, url?.user == nil, url?.password == nil, url?.query == nil, url?.fragment == nil,
                      url?.scheme == "https" || (url?.scheme == "http" && ["127.0.0.1","localhost"].contains(host))
                else {
                    tab = .recognition
                    error = L("请检查模型名称和 HTTPS 地址", "Check the model name and HTTPS endpoint.")
                    return
                }
            }
            if prefs.usesLocalQwen {
                let root = FileManager.default.homeDirectoryForCurrentUser
                    .appendingPathComponent("Library/Application Support/FlowType/local-model")
                guard FileManager.default.isExecutableFile(atPath: root.appendingPathComponent("venv/bin/python").path),
                      FileManager.default.fileExists(atPath: root.appendingPathComponent("1.7B/model.safetensors").path)
                else {
                    tab = .recognition
                    error = L("请先在项目目录运行本地模型安装命令，再保存。", "Run the local model setup command in the project folder before saving.")
                    return
                }
            }
            try keyChanges.save(for: prefs)
            try model.commit(prefs)
            model.options = false
        } catch {
            self.error = L("未能保存设置，请检查配置文件的写入权限。", "Couldn’t save settings. Check write access to the configuration files.")
        }
    }
}
