import AppKit

struct KeyStroke {
    static let keys: [String: CGKeyCode] = [
        "a":0, "s":1, "d":2, "f":3, "h":4, "g":5, "z":6, "x":7, "c":8, "v":9, "b":11,
        "q":12, "w":13, "e":14, "r":15, "y":16, "t":17, "1":18, "2":19, "3":20, "4":21,
        "6":22, "5":23, "equal":24, "9":25, "7":26, "minus":27, "8":28, "0":29, "bracketright":30,
        "o":31, "u":32, "bracketleft":33, "i":34, "p":35, "return":36, "l":37, "j":38, "quote":39,
        "k":40, "semicolon":41, "backslash":42, "comma":43, "slash":44, "n":45, "m":46,
        "period":47, "tab":48, "space":49, "grave":50, "delete":51, "escape":53,
        "f5":96, "f6":97, "f7":98, "f3":99, "f8":100, "f9":101, "f11":103, "f10":109, "f12":111,
        "home":115, "pageup":116, "forwarddelete":117, "f4":118, "end":119, "f2":120,
        "pagedown":121, "f1":122, "left":123, "right":124, "down":125, "up":126
    ]

    let code: CGKeyCode
    let flags: CGEventFlags

    init(_ combo: String) throws {
        let modifiers: [String: CGEventFlags] = [
            "cmd": .maskCommand, "shift": .maskShift, "ctrl": .maskControl,
            "alt": .maskAlternate, "fn": .maskSecondaryFn
        ]
        var parts = combo.components(separatedBy: "+")
        guard let key = parts.popLast(), let code = Self.keys[key] else { throw DiveError("不支持的按键") }
        var flags = CGEventFlags()
        for part in parts {
            guard let flag = modifiers[part], !flags.contains(flag) else { throw DiveError("无效的组合键") }
            flags.insert(flag)
        }
        self.code = code
        self.flags = flags
    }
}

@MainActor
enum Input {
    static let marker: Int64 = 0x464C4F5744495645

    static func key(_ stroke: KeyStroke, unicode: [UniChar] = [], post: (CGEvent) -> Void) throws {
        guard let down = CGEvent(keyboardEventSource: nil, virtualKey: stroke.code, keyDown: true),
              let up = CGEvent(keyboardEventSource: nil, virtualKey: stroke.code, keyDown: false) else {
            throw DiveError("无法创建键盘事件")
        }
        down.flags = stroke.flags
        up.flags = stroke.flags
        if !unicode.isEmpty { down.keyboardSetUnicodeString(stringLength: unicode.count, unicodeString: unicode) }
        post(down)
        post(up)
    }

    /// Keep each Unicode scalar intact, without using the system clipboard.
    static func type(_ text: String, post: (CGEvent) -> Void, validate: () throws -> Void) async throws {
        let stroke = try KeyStroke("a")
        var buffer: [UniChar] = []
        for scalar in text.unicodeScalars {
            if buffer.count + scalar.utf16.count > 20 {
                try validate()
                try key(stroke, unicode: buffer, post: post)
                buffer.removeAll(keepingCapacity: true)
                try await Task.sleep(for: .milliseconds(8))
            }
            buffer.append(contentsOf: scalar.utf16)
        }
        if !buffer.isEmpty {
            try validate()
            try key(stroke, unicode: buffer, post: post)
        }
    }

    private static func event(_ type: CGEventType, _ point: CGPoint, right: Bool = false) throws -> CGEvent {
        guard let event = CGEvent(
            mouseEventSource: nil, mouseType: type, mouseCursorPosition: point, mouseButton: right ? .right : .left
        ) else { throw DiveError("无法创建鼠标事件") }
        return event
    }

    static func hover(_ point: CGPoint, post: (CGEvent) -> Void) throws {
        post(try event(.mouseMoved, point))
    }

    static func click(_ point: CGPoint, button: String?, post: (CGEvent) -> Void) throws {
        guard button == "left" || button == "right" || button == "double" else { throw DiveError("点击类型无效") }
        let right = button == "right"
        for count in 1...(button == "double" ? 2 : 1) {
            let down = try event(right ? .rightMouseDown : .leftMouseDown, point, right: right)
            let up = try event(right ? .rightMouseUp : .leftMouseUp, point, right: right)
            for item in [down, up] {
                item.setIntegerValueField(.mouseEventClickState, value: Int64(count))
                post(item)
            }
        }
    }

    static func scroll(_ point: CGPoint, direction: String?, post: (CGEvent) -> Void) throws {
        guard direction == "up" || direction == "down",
              let event = CGEvent(scrollWheelEvent2Source: nil, units: .pixel, wheelCount: 1,
                                  wheel1: direction == "up" ? 320 : -320, wheel2: 0, wheel3: 0) else {
            throw DiveError("滚动方向无效")
        }
        try hover(point, post: post)
        event.location = point
        post(event)
    }

    static func drag(from start: CGPoint, to end: CGPoint, post: (CGEvent) -> Void,
                     validate: () throws -> Void) async throws {
        try validate()
        let release = try event(.leftMouseUp, start)
        post(try event(.leftMouseDown, start))
        defer { post(release) }
        for i in 1...18 {
            try await Task.sleep(for: .milliseconds(12))
            try validate()
            let t = CGFloat(i) / 18
            let point = CGPoint(x: start.x + (end.x - start.x) * t, y: start.y + (end.y - start.y) * t)
            release.location = point
            post(try event(.leftMouseDragged, point))
        }
    }
}
