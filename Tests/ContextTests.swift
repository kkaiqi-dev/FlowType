// Pure tests. No accessibility, screen capture, clipboard or keyboard access.
import Foundation

@main
struct ContextTests {
    static func anchors() {
        let start = "明天🗓️去"
        let end = "，可以吗？"
        let old = "上海"
        let text = start + old + end
        let box = InputAnchor(text, selection: NSRange(location: start.utf16.count, length: old.utf16.count),
                              reportedCount: text.utf16.count, rich: true)!
        precondition(box.before == start && box.after == end)
        precondition(box.inserted(in: start + "London" + end) == "London")
        precondition(box.inserted(in: start + "北京" + end) == "北京")
        precondition(box.inserted(in: start + end) == "")
        precondition(box.inserted(in: "其他内容") == nil)
        precondition(box.inserted(in: start + "北京" + "！") == nil)
        for skew in -3...3 {
            let position = text.utf16.count + skew
            let a = InputAnchor(text, selection: NSRange(location: position, length: 0),
                                reportedCount: position, rich: true)!
            precondition(a.before == text && a.after.isEmpty)
        }
        let middle = InputAnchor(text, selection: NSRange(location: text.utf16.count - 2, length: 0),
                                 reportedCount: text.utf16.count, rich: true)!
        precondition(middle.after == "吗？")
        let invalid = InputAnchor(text, selection: NSRange(location: NSNotFound, length: 0),
                                  reportedCount: text.utf16.count, rich: false)
        precondition(invalid == nil)
    }

    static func largeFields() {
        let left = String(repeating: "测试🛠️", count: 10_000)
        let right = String(repeating: "段落", count: 100)
        let box = InputAnchor(left + right, selection: NSRange(location: left.utf16.count, length: 0),
                              reportedCount: (left + right).utf16.count, rich: true)!
        precondition(box.before.count == 400 && box.after.count == 96)
        precondition(box.inserted(in: left + "加在这里。" + right) == "加在这里。")
        precondition(box.inserted(in: box.before + "a" + box.after, isSlice: true) == "a")
        precondition(box.inserted(in: "") == nil)
    }

    static func chat() {
        let window = CGRect(x: -1250, y: 120, width: 1080, height: 750)
        let field = CGRect(x: -880, y: 700, width: 600, height: 120)
        let box = ChatExcerpt.crop(window: window, field: field, lines: 6)!
        precondition(box.maxY + window.minY < field.minY && box.minX + window.minX == field.minX)
        precondition(box.width == 600 && box.height == 356)
        precondition(ChatExcerpt.crop(window: window, field: nil, lines: 0) == nil)
        let fallback = ChatExcerpt.crop(window: window, field: nil, lines: 6)!
        precondition(fallback.minX > 0 && fallback.maxY < window.height)
        let words = [
            (CGRect(x: 0.6, y: 0.36, width: 0.1, height: 0.08), "ASR"),
            (CGRect(x: 0.2, y: 0.35, width: 0.3, height: 0.08), "Qwen3"),
            (CGRect(x: 0.2, y: 0.1, width: 0.2, height: 0.08), "明天见"),
            (CGRect(x: 0.2, y: 0.8, width: 0.1, height: 0.08), "旧消息")
        ]
        precondition(ChatExcerpt.bottom(words, count: 2) == "Qwen3 ASR\n明天见")
        precondition(ChatExcerpt.bottom(words, count: 0).isEmpty)
    }

    static func amendments() {
        var sample = Amendment("请发给 Lisa")
        precondition(sample.observe("其它内容") && sample.change() == nil)
        precondition(sample.observe("请发给 Lisa") && sample.change() == nil)
        precondition(sample.observe("请发给 Liza") && sample.change() == "请发给 Liza")
        precondition(sample.change() == nil)
        precondition(sample.observe("请发给 Lisa") && sample.change() == "请发给 Lisa")
        precondition(!sample.observe("") && sample.change() == nil)
        var large = Amendment("短句")
        precondition(large.observe("短句"))
        precondition(!large.observe(String(repeating: "不相关的信息", count: 100)))
        precondition(large.change() == nil)
    }

    static func main() {
        for role: String? in [nil, "AXGroup", "AXWindow", "AXWebArea"] {
            precondition(ChatPaste.canUseResponder(bundle: "com.openai.codex", role: role, secure: false, hasWindow: true))
            precondition(!ChatPaste.canUseResponder(bundle: "com.openai.codex", role: role, secure: true, hasWindow: true))
            precondition(!ChatPaste.canUseResponder(bundle: "com.openai.codex", role: role, secure: false, hasWindow: false))
            precondition(!ChatPaste.canUseResponder(bundle: "com.apple.finder", role: role, secure: false, hasWindow: true))
        }
        for role in ["AXButton", "AXSecureTextField", "AXStaticText"] {
            precondition(!ChatPaste.canUseResponder(bundle: "com.openai.codex", role: role, secure: false, hasWindow: true))
        }
        // A host the user chose carries any role, including the read-only AXTextArea a
        // terminal reports, but never overrides secure input or a missing window.
        let chosen = ["com.googlecode.iterm2"]
        for role: String? in [nil, "AXTextArea", "AXButton", "AXStaticText"] {
            precondition(ChatPaste.canUseResponder(bundle: "com.googlecode.iterm2", role: role,
                                                   secure: false, hasWindow: true, chosen: chosen))
            precondition(!ChatPaste.canUseResponder(bundle: "com.googlecode.iterm2", role: role,
                                                    secure: true, hasWindow: true, chosen: chosen))
            precondition(!ChatPaste.canUseResponder(bundle: "com.googlecode.iterm2", role: role,
                                                    secure: false, hasWindow: false, chosen: chosen))
            // Choosing one host must not open any other.
            precondition(!ChatPaste.canUseResponder(bundle: "com.apple.terminal", role: role,
                                                    secure: false, hasWindow: true, chosen: chosen))
        }
        // An empty choice leaves the curated role gate exactly as it was.
        precondition(!ChatPaste.canUseResponder(bundle: "com.googlecode.iterm2", role: "AXTextArea",
                                                secure: false, hasWindow: true))
        precondition(!ChatPaste.canUseResponder(bundle: "com.openai.codex", role: "AXTextArea",
                                                secure: false, hasWindow: true))
        precondition(AppSurface.classify("com.apple.mail") == .email)
        precondition(AppSurface.classify("com.microsoft.VSCode") == .developer)
        precondition(AppSurface.classify("com.tencent.xinwechat") == .chat)
        precondition(AppSurface.classify("com.apple.mail.unknown") == .general)
        anchors()
        largeFields()
        chat()
        amendments()
        print("PASS AX UTF-16 anchors, rich-text skew, edit tracking, chat crop and OCR ordering")
    }
}
