import AppKit

@main
struct InputTests {
    static func main() {
        let alt = CGEventFlags(rawValue: CGEventFlags.maskAlternate.rawValue | 0x20)
        let shift = CGEventFlags(rawValue: CGEventFlags.maskShift.rawValue | 2)
        let right = CGEventFlags(rawValue: CGEventFlags.maskShift.rawValue | 4)
        var g = TriggerGesture()
        g.useFn = false
        func key(_ code: Int, _ flags: CGEventFlags, _ time: UInt64 = 10, dual: Bool = false,
                 _ intent: TriggerGesture.Intent = .start) -> TriggerGesture.Action? {
            g.flags(code, flags, time, dual: dual, intent: intent)
        }
        precondition(key(58,alt) == .preRecord)
        precondition(key(58,[]) == .toggle(false))
        precondition(key(58,alt,20,dual:false,.stop) == nil)
        precondition(key(58,[],21,dual:false,.stop) == .finish)
        precondition(key(58,alt) == .preRecord)
        precondition(g.interrupt() == .discard)
        precondition(key(58,[]) == nil)
        precondition(key(58,alt,30,dual:false,.stop) == nil)
        precondition(g.interrupt() == nil)
        precondition(key(58,[]) == nil)
        precondition(key(58,alt.union(.maskCommand)) == nil)
        precondition(key(58,[]) == nil)
        precondition(key(58,alt) == .preRecord)
        precondition(key(56,alt.union(shift)) == nil)
        precondition(key(56,alt) == nil)
        precondition(key(58,[]) == .toggle(true))
        precondition(key(56,shift) == nil)
        precondition(key(58,alt.union(shift)) == .preRecord)
        precondition(key(58,shift) == .toggle(true))
        precondition(key(56,[]) == nil)
        precondition(key(60,right) == nil)
        precondition(key(58,alt.union(right)) == nil)
        precondition(key(58,right) == nil)
        precondition(key(60,[]) == nil)
        precondition(key(61,.maskAlternate) == nil)
        precondition(key(61,[]) == nil)
        precondition(key(58,alt) == .preRecord)
        precondition(g.holdIfDue(10) == nil)
        precondition(key(58,[],900_000_000) == .discard)
        precondition(key(58,alt,40,dual:true) == .preRecord)
        precondition(g.holdIfDue(10) == nil)
        precondition(g.holdIfDue(40) == .hold(false))
        precondition(key(58,[],900_000_000,dual:true) == .finish)
        precondition(key(58,alt,45,dual:true) == .preRecord)
        precondition(key(58,[],46,dual:true) == .toggle(false))
        precondition(g.holdIfDue(45) == nil)
        precondition(key(58,alt) == .preRecord)
        precondition(g.expireTap(123) == nil)
        precondition(g.expireTap(10) == .discard)
        precondition(key(58,[]) == nil)
        precondition(key(58,alt) == .preRecord)
        precondition(g.reset() == .discard)
        precondition(key(58,[]) == nil)
        g.useFn = true
        let fn = CGEventFlags.maskSecondaryFn
        precondition(key(58,alt) == nil)
        precondition(key(58,[]) == nil)
        precondition(key(63,fn) == .preRecord)
        precondition(key(63,[]) == .toggle(false))
        precondition(key(63,fn,50,dual:false,.stop) == nil)
        precondition(key(63,[],51,dual:false,.stop) == .finish)
        precondition(key(63,fn) == .preRecord)
        precondition(key(56,fn.union(shift)) == nil)
        precondition(key(63,shift) == .toggle(true))
        precondition(key(56,[]) == nil)
        precondition(key(56,shift) == nil)
        precondition(key(63,fn.union(shift)) == .preRecord)
        precondition(key(63,shift) == .toggle(true))
        precondition(key(56,[]) == nil)
        precondition(key(63,fn,80,dual:true) == .preRecord)
        precondition(g.holdIfDue(80) == .hold(false))
        precondition(g.interrupt() == nil)
        precondition(g.holdIfDue(80) == nil)
        precondition(key(63,[]) == .finish)
        precondition(key(63,[]) == nil)
        precondition(key(63,fn) == .preRecord)
        precondition(g.interrupt() == .discard)
        precondition(key(63,[]) == nil)
        precondition(key(63,fn.union(alt)) == nil)
        precondition(key(63,[]) == nil)
        precondition(key(123,fn) == nil)
        // Exercise the real event filter in memory. Never post events to macOS.
        let hotkeys = Hotkeys()
        var actions: [TriggerGesture.Action] = []
        hotkeys.intent = { .start }
        hotkeys.onAction = { actions.append($0) }
        func event(_ type: CGEventType, _ key: Int64, _ flags: CGEventFlags) -> Bool {
            let e = CGEvent(source: nil)!
            e.type = type
            e.setIntegerValueField(.keyboardEventKeycode, value: key)
            e.timestamp = 12345678
            e.flags = flags
            return hotkeys.consume(type, e)
        }
        precondition(event(.flagsChanged, 63, fn))
        precondition(event(.keyDown, 63, fn))
        precondition(event(.keyUp, 63, []))
        precondition(event(.flagsChanged, 63, []))
        precondition(actions == [.preRecord, .toggle(false)])
        for code: Int64 in [51, 117, 123, 124, 125, 126, 122, 49] {
            actions = []
            precondition(event(.flagsChanged, 63, fn))
            precondition(!event(.keyDown, code, fn))
            precondition(!event(.keyUp, code, fn))
            precondition(event(.flagsChanged, 63, []))
            precondition(actions == [.preRecord, .discard])
        }
        actions = []
        hotkeys.intent = { .stop }
        precondition(event(.flagsChanged, 63, fn))
        precondition(event(.flagsChanged, 63, []))
        precondition(actions == [.finish])
        precondition(!event(.keyDown, 49, .maskControl))
        precondition(!event(.keyUp, 49, .maskControl))
        hotkeys.useFn = false
        precondition(!event(.flagsChanged, 63, fn))
        precondition(!event(.keyDown, 63, fn))
        precondition(!event(.keyUp, 63, []))
        precondition(!event(.flagsChanged, 63, []))
        precondition(actions == [.finish])
        precondition(Utterance.join([" 写一个", "Swift", "UI demo.", "   ", "Thanks!"]) == "写一个Swift UI demo. Thanks!")
        let t = Utterance()
        t.wavs = [Data(count: 44 + 16016), Data(count: 44 + 32016), Data(count: 44)]
        precondition(t.audioMS == 1501)
        t.expected = 3
        t.results = [1: "World!", 2: ""]
        precondition(!t.ready)
        t.results[0] = "Hello"
        precondition(t.ready && t.text == "Hello World!")
        // Chosen paste hosts are matched against a lowercased bundle id, so they are
        // stored in one canonical form, without blanks or duplicates, order preserved.
        precondition(Preferences.canonical(["com.googlecode.iTerm2"]) == ["com.googlecode.iterm2"])
        precondition(Preferences.canonical(["  com.apple.Terminal  "]) == ["com.apple.terminal"])
        precondition(Preferences.canonical(["a.b", "A.B", "a.b"]) == ["a.b"])
        precondition(Preferences.canonical(["", "   ", "\n"]).isEmpty)
        precondition(Preferences.canonical(["z.app", "a.app"]) == ["z.app", "a.app"])
        precondition(Preferences.canonical([String(repeating: "x", count: 257)]).isEmpty)
        print("PASS Fn and left Option toggle, chords, shift order, hold/timer, interruptions and ordered text")
    }
}
