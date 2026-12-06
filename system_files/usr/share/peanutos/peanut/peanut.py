#!/usr/bin/env python3
"""Peanut: the PeanutOS assistant window.

A GTK window holding a web view (ui/index.html). The page talks to the engine (peanut_core.py)
through a WebKit message handler; the engine answers by calling window.peanutReceive() in the page.
There is no network port: everything stays inside this process.
"""

import json
import os
import secrets
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, Gio, GLib, Gtk, WebKit2  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from peanut_core import Peanut  # noqa: E402

APP_ID = "org.peanutos.Peanut"
UI_FILE = os.path.join(HERE, "ui", "index.html")
UI_URI = GLib.filename_to_uri(UI_FILE, None)
DEBUG = bool(os.environ.get("PEANUT_DEBUG"))


class PeanutWindow(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Peanut")
        self.set_default_size(1060, 760)
        self.set_icon_name(APP_ID)

        # Only Peanut's own page gets this token, so a page shown in the preview panel can't talk to
        # the engine even if WebKit lets frames reach the message handler.
        self.token = secrets.token_urlsafe(24)
        manager = WebKit2.UserContentManager()
        manager.add_script(WebKit2.UserScript.new(
            f"if (location.href.split('#')[0] === {json.dumps(UI_URI)}) window.__peanutToken = {json.dumps(self.token)};",
            WebKit2.UserContentInjectedFrames.TOP_FRAME,
            WebKit2.UserScriptInjectionTime.START,
            None, None,
        ))
        manager.register_script_message_handler("peanut")
        manager.connect("script-message-received::peanut", self.on_page_message)
        self.view = WebKit2.WebView.new_with_user_content_manager(manager)

        settings = self.view.get_settings()
        settings.set_enable_developer_extras(DEBUG)
        settings.set_enable_write_console_messages_to_stdout(DEBUG)
        settings.set_allow_file_access_from_file_urls(False)
        settings.set_allow_universal_access_from_file_urls(False)
        settings.set_javascript_can_open_windows_automatically(False)
        settings.set_enable_back_forward_navigation_gestures(False)

        self.view.set_background_color(Gdk.RGBA(0.957, 0.925, 0.878, 1.0))
        self.view.connect("decide-policy", self.on_decide_policy)
        self.view.connect("context-menu", self.on_context_menu)
        self.add(self.view)

        self.engine = Peanut(self.emit_threadsafe)
        self.view.load_uri(UI_URI)
        self.connect("delete-event", self.on_close)

    # Engine -> page (from any thread)
    def emit_threadsafe(self, event):
        payload = json.dumps(event).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
        GLib.idle_add(self.run_script, f"window.peanutReceive && window.peanutReceive({payload});")

    def run_script(self, script):
        attempts = (
            lambda: self.view.evaluate_javascript(script, -1, None, None, None, None, None),
            lambda: self.view.evaluate_javascript(script, -1, None, None, None, None),
            lambda: self.view.run_javascript(script, None, None, None),
            lambda: self.view.run_javascript(script, None, None),
        )
        for attempt in attempts:
            try:
                attempt()
                break
            except (TypeError, AttributeError):
                continue
        return False

    # Page -> engine
    def on_page_message(self, _manager, result):
        try:
            value = result.get_js_value() if hasattr(result, "get_js_value") else result
            message = json.loads(value.to_string())
        except (ValueError, AttributeError):
            return
        if not isinstance(message, dict) or message.pop("token", None) != self.token:
            return  # not from Peanut's own page
        if message.get("type") == "pick_files":
            self.pick_files()
        else:
            self.engine.handle(message)

    def pick_files(self):
        chooser = Gtk.FileChooserNative.new("Attach files", self, Gtk.FileChooserAction.OPEN, "Attach", "Cancel")
        chooser.set_select_multiple(True)
        if chooser.run() == Gtk.ResponseType.ACCEPT:
            paths = [f.get_path() for f in chooser.get_files() if f.get_path()]
            if paths:
                self.engine.handle({"type": "attach_paths", "paths": paths})
        chooser.destroy()

    def on_decide_policy(self, _view, decision, decision_type):
        if decision_type not in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION, WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri() or ""
        is_nav = decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION
        if uri.split("#", 1)[0] == UI_URI and is_nav:
            return False
        # The preview panel (a sandboxed frame, see ui/app.js) may load only the files Peanut showed.
        # The page itself never navigates; only Peanut's own page gets the bridge token anyway.
        if is_nav and (uri in ("about:blank", "about:srcdoc") or self.engine.preview_allowed(uri)):
            return False
        decision.ignore()
        # Web links open in the browser, but only when clicked (a preview can't open tabs by itself).
        if uri.startswith(("http://", "https://")) and action.is_user_gesture():
            Gio.AppInfo.launch_default_for_uri(uri, None)
        return True

    @staticmethod
    def on_context_menu(*_args):
        return not DEBUG  # no "Reload" or "Inspect" menu unless debugging

    def on_close(self, *_args):
        self.engine.shutdown()
        return False


class PeanutApp(Gtk.Application):
    def __init__(self):
        flags = getattr(Gio.ApplicationFlags, "DEFAULT_FLAGS", Gio.ApplicationFlags.FLAGS_NONE)
        super().__init__(application_id=APP_ID, flags=flags)

    def do_activate(self):
        window = self.props.active_window or PeanutWindow(self)
        window.show_all()
        window.present()


def main():
    GLib.set_prgname(APP_ID)
    GLib.set_application_name("Peanut")
    return PeanutApp().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
