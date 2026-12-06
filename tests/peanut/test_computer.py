#!/usr/bin/env python3
"""Tests for Peanut's mouse and keyboard (peanut_computer.py and the computer tool), with a pretend
KDE remote desktop portal. Run: python3 tests/peanut/test_computer.py
"""

import json
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(REPO, "system_files/usr/share/peanutos/peanut"))
os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp(prefix="peanut-computer-")
import peanut_computer as pc  # noqa: E402
import peanut_mcp  # noqa: E402

SCREENS = [{"node": 41, "x": 0, "y": 0, "w": 1920, "h": 1080}, {"node": 42, "x": 1920, "y": 0, "w": 2560, "h": 1440}]


class FakePortal:
    opened = 0

    def __init__(self):
        self.calls = []
        self.session = None

    def open(self, token):
        FakePortal.opened += 1
        self.session = "/session/1"
        self.calls.append(("open", token))
        return list(SCREENS), "token-2"

    def close(self):
        self.session = None
        self.calls.append(("close",))

    def move(self, node, x, y):
        self.calls.append(("move", node, round(x), round(y)))

    def button(self, code, pressed):
        self.calls.append(("button", code, pressed))

    def scroll(self, axis, steps):
        self.calls.append(("scroll", axis, steps))

    def key(self, keysym, pressed):
        self.calls.append(("key", keysym, pressed))


def main():
    # Keys
    assert pc.char_keysym("a") == 0x61 and pc.char_keysym("A") == 0x41 and pc.char_keysym("\n") == 0xFF0D
    assert pc.char_keysym("é") == 0xE9 and pc.char_keysym("€") == 0x010020AC
    assert pc.parse_keys("ctrl+S") == [0xFFE3, 0x73] and pc.parse_keys("Super") == [0xFFEB]
    assert pc.parse_keys("alt + F4") == [0xFFE9, 0xFFC1]
    for bad in ("", "ctrl+banana"):
        try:
            pc.parse_keys(bad)
            raise AssertionError("should refuse " + bad)
        except pc.ComputerError:
            pass
    print("ok  keys: characters, names and combinations")

    # Screenshot pixels -> the right screen, in its own coordinates (two screens side by side)
    image_w, image_h = 1568, 504  # the whole 4480x1440 desktop, shrunk
    assert pc.to_stream(784, 252, image_w, image_h, SCREENS[:1] + SCREENS[1:])[0] == 42
    node, x, y = pc.to_stream(100, 100, image_w, image_h, SCREENS)
    assert node == 41 and round(x) == 286 and round(y) == 286, (node, x, y)
    for args in ((100, 400), (2000, 10), (-1, 5)):
        try:
            pc.to_stream(*args, image_w, image_h, SCREENS)
            raise AssertionError(f"{args} should be refused")
        except pc.ComputerError:
            pass
    print("ok  coordinates: from the screenshot to the right screen")

    # Actions through the portal; KDE's permission is asked once and its token kept
    saved = []
    computer = pc.Computer(lambda: "token-1", saved.append, portal_factory=FakePortal, sleep=lambda _s: None)
    base = {"image_w": image_w, "image_h": image_h}
    assert computer.do({"action": "click", "x": 100, "y": 100, **base}).startswith("Click at")
    portal = computer.portal
    assert portal.calls[:4] == [("open", "token-1"), ("move", 41, 286, 286), ("button", 0x110, True), ("button", 0x110, False)], portal.calls
    assert saved == ["token-2"]
    portal.calls.clear()
    computer.do({"action": "double_click", "x": 100, "y": 100, **base})
    assert [c[0] for c in portal.calls] == ["move", "button", "button", "button", "button"]
    portal.calls.clear()
    computer.do({"action": "right_click", "x": 1500, "y": 400, **base})
    assert portal.calls[1] == ("button", 0x111, True)
    portal.calls.clear()
    computer.do({"action": "drag", "x": 100, "y": 100, "to_x": 200, "to_y": 100, **base})
    assert portal.calls[1] == ("button", 0x110, True) and portal.calls[-1] == ("button", 0x110, False)
    assert portal.calls[-2] == ("move", 41, 571, 286), portal.calls[-2]
    portal.calls.clear()
    computer.do({"action": "scroll", "x": 10, "y": 10, "direction": "up", "amount": 5, **base})
    assert portal.calls[-1] == ("scroll", 0, -5)
    portal.calls.clear()
    computer.do({"action": "type", "text": "Hi!"})
    assert portal.calls == [("key", 0x48, True), ("key", 0x48, False), ("key", 0x69, True), ("key", 0x69, False),
                            ("key", 0x21, True), ("key", 0x21, False)], portal.calls
    portal.calls.clear()
    computer.do({"action": "key", "keys": "ctrl+shift+t"})
    assert portal.calls == [("key", 0xFFE3, True), ("key", 0xFFE1, True), ("key", 0x74, True),
                            ("key", 0x74, False), ("key", 0xFFE1, False), ("key", 0xFFE3, False)], portal.calls
    assert FakePortal.opened == 1, "one KDE permission for all of these"
    for bad in ({"action": "click"}, {"action": "type", "text": ""}, {"action": "juggle"}):
        try:
            computer.do(dict(bad, **base))
            raise AssertionError(f"{bad} should be refused")
        except pc.ComputerError:
            pass
    computer.close()
    assert portal.calls[-1] == ("close",) and computer.portal is None
    print("ok  actions: click, double, right, drag, scroll, type and keys; one permission, closed after")

    def broken():
        raise RuntimeError("no session bus")

    try:
        pc.Computer(lambda: "", saved.append, portal_factory=broken).do({"action": "key", "keys": "enter"})
        raise AssertionError("should explain")
    except pc.ComputerError as exc:
        assert "isn't available" in str(exc), exc
    print("ok  no desktop: a plain explanation")

    # The computer tool: looks first, then sends the action with the screenshot's size, then shows the result
    sent = []
    shots = []

    def fake_shot(args):
        shots.append(args)
        peanut_mcp.save_screen(1568, 504)
        return [{"type": "image", "data": "x", "mimeType": "image/png"}, peanut_mcp.text("Screenshot (screen).")], False

    peanut_mcp.tool_screenshot = fake_shot
    peanut_mcp.ask_peanut = lambda request: sent.append(request) or {"ok": True, "text": "Click at (10, 20)."}
    peanut_mcp.time.sleep = lambda _s: None
    content, failed = peanut_mcp.tool_computer({"action": "click", "x": 10, "y": 20})
    assert failed and "Nothing happened yet" in content[0]["text"] and not sent, content
    content, failed = peanut_mcp.tool_computer({"action": "click", "x": 10, "y": 20})
    assert not failed and content[0]["text"] == "Click at (10, 20)." and content[1]["type"] == "image", content
    assert sent[0] == {"type": "computer", "action": "click", "x": 10, "y": 20, "image_w": 1568, "image_h": 504}, sent
    with open(peanut_mcp.screen_file()) as f:
        assert json.load(f)["w"] == 1568
    peanut_mcp.ask_peanut = lambda request: {"ok": False, "text": "You didn't allow Peanut to control the mouse and keyboard, so it didn't."}
    content, failed = peanut_mcp.tool_computer({"action": "type", "text": "hello"})
    assert failed and "didn't allow" in content[0]["text"], content
    print("ok  computer tool: screenshot first, sizes sent along, result shown, refusals explained")
    print("all computer tests passed")


if __name__ == "__main__":
    main()
