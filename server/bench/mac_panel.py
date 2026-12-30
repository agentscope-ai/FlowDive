"""AppKit target that remains off screen. No accessibility or input injection APIs."""

from io import BytesIO
import re
from time import perf_counter as clock

import AppKit as A
import objc
from PIL import Image


class FDButton(A.NSButton):
    def drawRect_(self, rect):
        if self.selected:
            A.NSColor.blackColor().setFill()
        else:
            self.color.setFill()
        A.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            self.bounds(), 32, 32
        ).fill()


class FDTarget(A.NSObject):
    @objc.IBAction
    def choose_(self, sender):
        self.received = clock()
        self.calls += 1
        self.selected = sender.tag()
        sender.selected = True
        sender.setNeedsDisplay_(True)


class Panel:
    def __init__(self):
        app = A.NSApplication.sharedApplication()
        if app.activationPolicy() != A.NSApplicationActivationPolicyProhibited:
            raise RuntimeError("Cannot guarantee offscreen operation")
        self.window = A.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            ((0, 0), (1280, 736)),
            A.NSWindowStyleMaskBorderless,
            A.NSBackingStoreBuffered,
            False,
        )
        self.window.setReleasedWhenClosed_(False)
        self.view = self.window.contentView()
        self.target = FDTarget.alloc().init()
        self.target.calls = 0
        self.buttons = []
        self.version = 0
        for side, x in enumerate((170, 810)):
            button = FDButton.alloc().initWithFrame_(((x, 268), (300, 200)))
            button.setBordered_(False)
            button.setTarget_(self.target)
            button.setAction_("choose:")
            button.setTag_(side)
            self.view.addSubview_(button)
            self.buttons.append(button)
        self.reset(0)

    def reset(self, blue):
        self.version += 1
        self.blue = blue
        self.target.selected = -1
        self.target.received = None
        for i, button in enumerate(self.buttons):
            button.color = (
                A.NSColor.systemBlueColor()
                if i == blue
                else A.NSColor.systemGreenColor()
            )
            button.selected = False
            button.setNeedsDisplay_(True)
        self.window.makeFirstResponder_(self.view)

    def ticket(self):
        return (
            self.version,
            self.window.windowNumber(),
            self.window.firstResponder(),
            self.target.calls,
        )

    def frame(self):
        if self.window.isVisible():
            raise RuntimeError("Unexpected visible window")
        with objc.autorelease_pool():
            bounds = self.view.bounds()
            rep = self.view.bitmapImageRepForCachingDisplayInRect_(bounds)
            self.view.cacheDisplayInRect_toBitmapImageRep_(bounds, rep)
            data = rep.representationUsingType_properties_(
                A.NSBitmapImageFileTypeJPEG, {A.NSImageCompressionFactor: 0.91}
            )
            image = Image.open(BytesIO(bytes(data))).convert("RGB")
            if image.size != (1280, 736):
                image = image.resize((1280, 736))
            buffer = BytesIO()
            image.save(buffer, format="JPEG", quality=90)
            return buffer.getvalue()

    def fire(self, text, stop, ticket):
        if ticket != self.ticket():
            return "stale"
        match = re.fullmatch(r"click:([0-9]{1,4}),([0-9]{1,4})", text.strip())
        if stop != "stop" or not match:
            return "invalid"
        x, y = map(int, match.groups())
        if not (0 <= x < 1280 and 0 <= y < 736):
            return "outside"
        target = self.view.hitTest_((x, 735 - y))
        if target not in self.buttons:
            return "outside"
        if not target.sendAction_to_(target.action(), self.target):
            return "not_sent"
        return "sent"

    def close(self):
        self.window.close()


def center(jpeg, side):
    return Image.open(BytesIO(jpeg)).convert("RGB").getpixel((320 + 640 * side, 368))
