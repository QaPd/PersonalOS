"""Peanut's hands: mouse and keyboard, through KDE's remote desktop permission.

Peanut moves the pointer, clicks, scrolls and types the way remote-desktop apps do on Wayland: through
the xdg-desktop-portal RemoteDesktop interface (with a ScreenCast source, which gives the screens'
positions so a click lands where Claude saw it in a screenshot). The first time, KDE shows its own
window asking the person to allow it; Peanut keeps the "restore token" KDE hands back, so later sessions
don't ask again until the person takes the permission away. While Peanut is allowed in, KDE shows that
remote control is on. Peanut lets the session go after a few minutes of not using it.

The engine (peanut_core.py) owns one Computer. Claude reaches it through the `computer` tool in
peanut_mcp.py, which sends requests over Peanut's private socket. Coordinates are pixels in the last
full-screen screenshot Claude saw.
"""

import threading
import time

PORTAL = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
REMOTE = "org.freedesktop.portal.RemoteDesktop"
SCREENCAST = "org.freedesktop.portal.ScreenCast"
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"

KEYBOARD, POINTER = 1, 2
MONITOR = 1
PERSIST_UNTIL_REVOKED = 2
IDLE_SECONDS = 600  # let the remote control session go after 10 minutes without use

BUTTONS = {"left": 0x110, "right": 0x111, "middle": 0x112}  # Linux input event codes
# X keysyms for named keys (characters use their own: see char_keysym).
KEYSYMS = {
    "ctrl": 0xFFE3, "control": 0xFFE3, "shift": 0xFFE1, "alt": 0xFFE9, "altgr": 0xFE03,
    "super": 0xFFEB, "meta": 0xFFEB, "win": 0xFFEB, "windows": 0xFFEB, "cmd": 0xFFEB,
    "enter": 0xFF0D, "return": 0xFF0D, "tab": 0xFF09, "escape": 0xFF1B, "esc": 0xFF1B,
    "backspace": 0xFF08, "delete": 0xFFFF, "del": 0xFFFF, "insert": 0xFF63, "home": 0xFF50, "end": 0xFF57,
    "pageup": 0xFF55, "page_up": 0xFF55, "pagedown": 0xFF56, "page_down": 0xFF56,
    "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54, "space": 0x20,
    "printscreen": 0xFF61, "print": 0xFF61, "menu": 0xFF67, "capslock": 0xFFE5,
    **{f"f{n}": 0xFFBE + n - 1 for n in range(1, 13)},
}
MODIFIERS = {0xFFE3, 0xFFE1, 0xFFE9, 0xFE03, 0xFFEB}


class ComputerError(Exception):
    """Something the person or Claude should hear about, in plain words."""


def char_keysym(ch):
    """The X keysym that types this character (KDE picks the key and any Shift for the layout)."""
    if ch == "\n":
        return 0xFF0D
    if ch == "\t":
        return 0xFF09
    code = ord(ch)
    if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF:
        return code
    return 0x01000000 + code


def parse_keys(combo):
    """'ctrl+shift+t' -> keysyms to press in order (and release in reverse)."""
    parts = [p.strip() for p in str(combo or "").replace(" ", "").split("+") if p.strip()]
    if not parts:
        raise ComputerError("Say which keys to press, like ctrl+s or alt+tab.")
    syms = []
    for part in parts:
        low = part.lower()
        if low in KEYSYMS:
            syms.append(KEYSYMS[low])
        elif len(part) == 1:
            syms.append(char_keysym(part.lower() if len(parts) > 1 else part))
        else:
            raise ComputerError(f"Peanut doesn't know the key “{part}”.")
    return syms


def stream_bounds(streams):
    left = min(s["x"] for s in streams)
    top = min(s["y"] for s in streams)
    right = max(s["x"] + s["w"] for s in streams)
    bottom = max(s["y"] + s["h"] for s in streams)
    return left, top, right - left, bottom - top


def to_stream(x, y, image_w, image_h, streams):
    """A point in the screenshot (image_w x image_h, covering all shared screens) -> (stream, x, y)."""
    if not streams:
        raise ComputerError("No screens are shared with Peanut.")
    if not (image_w and image_h):
        raise ComputerError("Take a screenshot of the whole screen first, then click on what's in it.")
    if not (0 <= x < image_w and 0 <= y < image_h):
        raise ComputerError(f"({x:.0f}, {y:.0f}) is outside the screenshot ({image_w}x{image_h}).")
    left, top, width, height = stream_bounds(streams)
    gx = left + x * width / image_w
    gy = top + y * height / image_h
    for s in streams:
        if s["x"] <= gx < s["x"] + s["w"] and s["y"] <= gy < s["y"] + s["h"]:
            return s["node"], gx - s["x"], gy - s["y"]
    raise ComputerError("That spot is between screens, on none of the screens shared with Peanut.")


class Portal:
    """A RemoteDesktop portal session over D-Bus (needs a desktop session; uses GLib/Gio)."""

    def __init__(self):
        from gi.repository import Gio, GLib  # only in the real app, so tests can run without GTK
        self.Gio, self.GLib = Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.sender = self.bus.get_unique_name().lstrip(":").replace(".", "_")
        self.session = None
        self.counter = 0

    def _token(self):
        self.counter += 1
        return f"peanut{int(time.time())}{self.counter}"

    def _call(self, interface, method, signature, args, path=PORTAL_PATH):
        GLib = self.GLib
        return self.bus.call_sync(
            PORTAL, path, interface, method, GLib.Variant(signature, args) if signature else None,
            None, self.Gio.DBusCallFlags.NONE, -1, None,
        )

    def _request(self, interface, method, signature, args_without_options, options, timeout=180):
        """Call a portal method that answers later with a Response signal; return its results."""
        GLib = self.GLib
        token = self._token()
        options = dict(options, handle_token=GLib.Variant("s", token))
        path = f"/org/freedesktop/portal/desktop/request/{self.sender}/{token}"
        context = GLib.MainContext.new()
        context.push_thread_default()
        answer = {}

        def on_response(_conn, _sender, _path, _iface, _signal, params):
            code, results = params.unpack()
            answer["code"], answer["results"] = code, results

        sub = self.bus.signal_subscribe(PORTAL, REQUEST, "Response", path, None, self.Gio.DBusSignalFlags.NONE, on_response)
        try:
            self._call(interface, method, signature, (*args_without_options, options))
            deadline = time.monotonic() + timeout
            while "code" not in answer and time.monotonic() < deadline:
                context.iteration(False) or time.sleep(0.02)
        finally:
            self.bus.signal_unsubscribe(sub)
            context.pop_thread_default()
        if "code" not in answer:
            raise ComputerError("KDE didn't answer in time. Try again.")
        if answer["code"] == 1:
            raise ComputerError("You didn't allow Peanut to control the mouse and keyboard, so it didn't.")
        if answer["code"] != 0:
            raise ComputerError("KDE couldn't start remote control for Peanut.")
        return answer["results"]

    def open(self, restore_token=""):
        """Ask KDE for keyboard, pointer and the screens. Returns (streams, new restore token)."""
        GLib = self.GLib
        session_token = self._token()
        self._request(REMOTE, "CreateSession", "(a{sv})", (), {"session_handle_token": GLib.Variant("s", session_token)})
        self.session = f"/org/freedesktop/portal/desktop/session/{self.sender}/{session_token}"
        devices = {
            "types": GLib.Variant("u", KEYBOARD | POINTER),
            "persist_mode": GLib.Variant("u", PERSIST_UNTIL_REVOKED),
        }
        if restore_token:
            devices["restore_token"] = GLib.Variant("s", restore_token)
        self._request(REMOTE, "SelectDevices", "(oa{sv})", (self.session,), devices)
        self._request(SCREENCAST, "SelectSources", "(oa{sv})", (self.session,),
                      {"types": GLib.Variant("u", MONITOR), "multiple": GLib.Variant("b", True)})
        results = self._request(REMOTE, "Start", "(osa{sv})", (self.session, ""), {})
        streams = []
        for node, props in results.get("streams") or []:
            (x, y), (w, h) = props.get("position", (0, 0)), props.get("size", (0, 0))
            if w and h:
                streams.append({"node": int(node), "x": x, "y": y, "w": w, "h": h})
        if not results.get("devices", 0) & POINTER or not streams:
            self.close()
            raise ComputerError("KDE allowed remote control without the pointer or a screen. Allow both, then try again.")
        return streams, results.get("restore_token", "")

    def close(self):
        if self.session:
            try:
                self._call(SESSION, "Close", None, None, path=self.session)
            except Exception:
                pass
            self.session = None

    def _notify(self, method, signature, *args):
        self._call(REMOTE, method, signature, (self.session, {}, *args))

    def move(self, node, x, y):
        self._notify("NotifyPointerMotionAbsolute", "(oa{sv}udd)", node, float(x), float(y))

    def button(self, code, pressed):
        self._notify("NotifyPointerButton", "(oa{sv}iu)", code, 1 if pressed else 0)

    def scroll(self, axis, steps):
        self._notify("NotifyPointerAxisDiscrete", "(oa{sv}ui)", axis, steps)

    def key(self, keysym, pressed):
        self._notify("NotifyKeyboardKeysym", "(oa{sv}iu)", keysym, 1 if pressed else 0)


class Computer:
    """What the engine calls: opens the portal when needed and does one action at a time."""

    def __init__(self, get_token, save_token, portal_factory=Portal, sleep=time.sleep):
        self.get_token, self.save_token = get_token, save_token
        self.portal_factory, self.sleep = portal_factory, sleep
        self.portal, self.streams = None, []
        self.lock = threading.Lock()
        self.last_used = 0.0
        threading.Thread(target=self._idle_watch, daemon=True).start()

    def _idle_watch(self):
        while True:
            time.sleep(30)
            with self.lock:
                if self.portal and time.monotonic() - self.last_used > IDLE_SECONDS:
                    self._close()

    def _close(self):
        if self.portal:
            self.portal.close()
        self.portal, self.streams = None, []

    def close(self):
        with self.lock:
            self._close()

    def _ensure(self):
        if self.portal and self.portal.session:
            return
        try:
            portal = self.portal_factory()
        except ComputerError:
            raise
        except Exception as exc:
            raise ComputerError(f"Remote control isn't available on this desktop ({exc}).") from exc
        try:
            streams, token = portal.open(self.get_token())
        except ComputerError:
            raise
        except Exception as exc:
            raise ComputerError(f"KDE's remote control didn't start: {exc}") from exc
        self.portal, self.streams = portal, streams
        if token:
            self.save_token(token)

    def do(self, request):
        """One action from the computer tool. Returns a sentence about what happened."""
        action = str(request.get("action", ""))
        with self.lock:
            self._ensure()
            self.last_used = time.monotonic()
            p, pause = self.portal, self.sleep
            if action in ("click", "double_click", "right_click", "middle_click", "move", "drag", "scroll"):
                node, x, y = to_stream(float(request.get("x", -1)), float(request.get("y", -1)),
                                       int(request.get("image_w") or 0), int(request.get("image_h") or 0), self.streams)
                p.move(node, x, y)
                pause(0.05)
            if action in ("click", "double_click", "right_click", "middle_click"):
                name = {"right_click": "right", "middle_click": "middle"}.get(action, str(request.get("button") or "left"))
                button = BUTTONS.get(name, BUTTONS["left"])
                for _ in range(2 if action == "double_click" else 1):
                    p.button(button, True)
                    pause(0.04)
                    p.button(button, False)
                    pause(0.08)
                return f"{action.replace('_', ' ').capitalize()} at ({request.get('x')}, {request.get('y')})."
            if action == "move":
                return f"Moved the pointer to ({request.get('x')}, {request.get('y')})."
            if action == "drag":
                to = to_stream(float(request.get("to_x", -1)), float(request.get("to_y", -1)),
                               int(request.get("image_w") or 0), int(request.get("image_h") or 0), self.streams)
                p.button(BUTTONS["left"], True)
                pause(0.1)
                for step in range(1, 11):  # glide there, so apps see a drag
                    p.move(to[0], x + (to[1] - x) * step / 10, y + (to[2] - y) * step / 10)
                    pause(0.02)
                p.button(BUTTONS["left"], False)
                return f"Dragged from ({request.get('x')}, {request.get('y')}) to ({request.get('to_x')}, {request.get('to_y')})."
            if action == "scroll":
                direction = str(request.get("direction") or "down")
                amount = max(1, min(int(request.get("amount") or 3), 30))
                axis = 1 if direction in ("left", "right") else 0
                p.scroll(axis, amount if direction in ("down", "right") else -amount)
                return f"Scrolled {direction} {amount} steps."
            if action == "type":
                text = str(request.get("text") or "")
                if not text:
                    raise ComputerError("Say what to type.")
                for ch in text[:5000]:
                    sym = char_keysym(ch)
                    p.key(sym, True)
                    p.key(sym, False)
                    pause(0.008)
                return f"Typed {len(text[:5000])} characters."
            if action == "key":
                syms = parse_keys(request.get("keys"))
                for sym in syms:
                    p.key(sym, True)
                    pause(0.02)
                for sym in reversed(syms):
                    p.key(sym, False)
                    pause(0.02)
                return f"Pressed {request.get('keys')}."
            raise ComputerError(f"Peanut can't do “{action}” with the mouse and keyboard.")
