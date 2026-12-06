#!/usr/bin/env python3
"""Drive Peanut's window in headless Chrome against the real engine and the fake `claude`.

Run: python3 tests/peanut/ui_check.py [output_dir]
Needs Playwright for Python and a Chrome/Chromium (set PEANUT_CHROME to its path).
Saves screenshots of the setup screen, an approval card and a finished answer.
"""

import json
import os
import queue
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_engine import PEANUT, setup_home  # noqa: E402

from playwright.sync_api import sync_playwright  # noqa: E402


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "/tmp/peanut-ui"
    os.makedirs(out_dir, exist_ok=True)
    setup_home()
    os.environ["FAKE_CLAUDE_LOGGED_OUT"] = "1"
    sys.path.insert(0, PEANUT)
    import peanut_core

    events = queue.Queue()
    engine = peanut_core.Peanut(events.put)
    errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("PEANUT_CHROME", "/usr/bin/google-chrome"))
        page = browser.new_page(viewport={"width": 1060, "height": 760}, device_scale_factor=1)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.expose_function("peanutDevSend", lambda payload: engine.handle(json.loads(payload)))

        def pump(seconds, until=None):
            deadline = time.time() + seconds
            while time.time() < deadline:
                try:
                    ev = events.get(timeout=0.05)
                except queue.Empty:
                    page.wait_for_timeout(30)
                    continue
                page.evaluate("ev => window.peanutReceive(ev)", ev)
                if until and until(ev):
                    page.wait_for_timeout(250)
                    return ev
            if until:
                raise AssertionError("timed out waiting")
            return None

        page.goto("file://" + os.path.join(PEANUT, "ui", "index.html"))
        pump(4, until=lambda e: e["type"] == "state")
        page.screenshot(path=os.path.join(out_dir, "1-setup.png"))
        assert page.is_visible("#setup") and not page.is_visible("#messages")

        os.environ.pop("FAKE_CLAUDE_LOGGED_OUT")
        page.evaluate("() => window.peanutDevSend(JSON.stringify({type: 'hello'}))")
        pump(5, until=lambda e: e["type"] == "state")
        assert page.is_visible("#welcome")
        page.screenshot(path=os.path.join(out_dir, "2-welcome.png"))

        page.fill("#input", "What's in my home folder?")
        page.press("#input", "Enter")
        pump(20, until=lambda e: e["type"] == "approval")
        page.screenshot(path=os.path.join(out_dir, "3-approval.png"))

        page.click(".approval button.primary")
        pump(20, until=lambda e: e["type"] == "turn_end")
        pump(0.5)
        page.click(".tool-head")
        page.wait_for_timeout(200)
        page.screenshot(path=os.path.join(out_dir, "4-answer.png"))
        assert page.locator(".chat-item.active").count() == 1

        page.click("#modes button[data-mode='auto']")
        page.wait_for_timeout(150)
        assert "Auto mode" in page.inner_text("#mode-hint")
        page.screenshot(path=os.path.join(out_dir, "5-auto.png"), clip={"x": 248, "y": 0, "width": 812, "height": 60})

        # Model and effort pickers
        settled = lambda e: e["type"] == "settings"  # noqa: E731
        assert page.input_value("#model") == "default" and "Opus 5.5" in page.inner_text("#model option[value='default']")
        page.select_option("#model", "claude-opus-4-6")
        pump(3, until=settled)
        assert page.input_value("#model") == "claude-opus-4-6"
        assert page.locator("#effort option[value='xhigh']").is_disabled()
        page.select_option("#effort", "max")
        pump(3, until=settled)
        assert engine.settings["effort"] == "max" and engine.settings["model"] == "claude-opus-4-6"
        page.select_option("#model", "claude-haiku-4-5")
        pump(3, until=settled)
        assert page.locator("#effort").is_disabled()
        page.select_option("#model", "claude-opus-4-7")
        pump(3, until=settled)
        assert page.input_value("#effort") == "max", "effort comes back for a model that takes it"
        composer = page.locator(".composer").bounding_box()
        page.screenshot(path=os.path.join(out_dir, "6-pickers.png"), clip=composer)

        page.select_option("#model", "claude-fable-5-2")
        page.wait_for_timeout(200)
        assert page.is_visible("#modal") and "usage credits" in page.inner_text("#modal-text")
        page.screenshot(path=os.path.join(out_dir, "7-credits.png"))
        page.click("#modal-cancel")
        pump(0.5)
        assert page.input_value("#model") == "claude-opus-4-7" and engine.settings["model"] == "claude-opus-4-7"
        page.select_option("#model", "claude-fable-5-2")
        page.click("#modal-ok")
        pump(3, until=settled)
        assert engine.settings["model"] == "claude-fable-5-2" and "usage credits" in page.inner_text("#model option:checked")

        page.select_option("#model", "__other")
        page.fill("#modal-input", "my model")
        page.click("#modal-ok")
        assert page.is_visible("#modal-error") and "doesn't look like" in page.inner_text("#modal-error")
        page.fill("#modal-input", "claude-opus-6")
        page.screenshot(path=os.path.join(out_dir, "8-other-model.png"))
        page.press("#modal-input", "Enter")
        pump(3, until=settled)
        assert engine.settings["model"] == "claude-opus-6" and page.input_value("#model") == "claude-opus-6"

        # Attachments: drop a picture, it becomes a chip, it goes along with the message
        page.evaluate("""() => {
            const bytes = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/58BAwAI/AL+hc2rNAAAAABJRU5ErkJggg=='), c => c.charCodeAt(0));
            const dt = new DataTransfer();
            dt.items.add(new File([bytes], 'drawing.png', {type: 'image/png'}));
            document.dispatchEvent(new DragEvent('dragenter', {dataTransfer: dt, bubbles: true, cancelable: true}));
            document.dispatchEvent(new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
        }""")
        pump(5, until=lambda e: e["type"] == "attached")
        assert page.locator("#attachments .chip").count() == 1 and page.is_hidden("#drop-overlay")
        assert "drawing.png" in page.inner_text("#attachments")
        page.fill("#input", "quick, what is this drawing?")
        page.screenshot(path=os.path.join(out_dir, "9-attached.png"), clip=page.locator(".composer").bounding_box())
        page.press("#input", "Enter")
        pump(20, until=lambda e: e["type"] == "turn_end")
        assert page.locator(".msg.user .chip").count() >= 1 and page.is_hidden("#attachments")

        # A tool's picture shows in the chat; Markdown pictures load only from this PC
        page.fill("#input", "take a picture")
        page.press("#input", "Enter")
        pump(20, until=lambda e: e["type"] == "turn_end")
        assert page.locator(".tool-image").count() >= 1
        chart = os.path.join(os.environ["HOME"], "chart.png")
        shutil.copy(os.path.join(PEANUT, "ui", "peanut.png"), chart)
        page.evaluate("""(chart) => {
            window.peanutReceive({type: 'text_start', seg: 'x:0'});
            window.peanutReceive({type: 'text_final', seg: 'x:0', text: `Here it is:\\n\\n![The chart](${chart})\\n\\n![tracker](https://example.com/t.png)`});
        }""", chart)
        local = page.locator(".md-image").last
        assert local.get_attribute("src") == "file://" + chart, local.get_attribute("src")
        assert page.locator("img[src^='https://']").count() == 0 and page.locator("a[href='https://example.com/t.png']").count() == 1

        # The preview panel: a page Peanut made runs in a sandboxed frame next to the chat
        app_page = os.path.join(os.environ["HOME"], "counter.html")
        with open(app_page, "w") as f:
            f.write("<!doctype html><body style='font:20px sans-serif;background:#fff3e0'><h1>Peanut counter</h1>"
                    "<button onclick='n.textContent=+n.textContent+1'>Add</button> <b id=n>0</b>"
                    "<script>document.body.dataset.ran='yes'</script></body>")
        engine.show_file(app_page, "Peanut counter", from_tool=True)
        pump(3, until=lambda e: e["type"] == "preview")
        assert page.is_visible("#preview") and page.inner_text("#preview-title") == "Peanut counter"
        frame = page.frame(name="peanut-preview")
        assert frame is not None and frame.evaluate("document.body.dataset.ran") == "yes"
        assert page.get_attribute("iframe[name='peanut-preview']", "sandbox") == "allow-scripts allow-forms allow-modals allow-pointer-lock"
        page.screenshot(path=os.path.join(out_dir, "10-preview.png"))
        page.click("#preview-close")
        assert page.is_hidden("#preview")
        page.click(".reopen")
        assert page.is_visible("#preview")
        notes = os.path.join(os.environ["HOME"], "plan.md")
        with open(notes, "w") as f:
            f.write("# Plan\n\n- [x] Roblox\n- [ ] Click and type\n")
        engine.show_file(notes)
        pump(3, until=lambda e: e["type"] == "preview")
        assert "Click and type" in page.inner_text("#preview-body") and page.locator("#preview-body h1").count() == 1
        page.keyboard.press("Escape")
        assert page.is_hidden("#preview")

        # On your phone: the button is on for a chat that's open remotely
        assert page.is_enabled("#remote")
        page.evaluate("s => window.peanutReceive({type: 'remote', session: s, open: true, name: 'Peanut: test'})", engine.current)
        assert "Open on your phone" in page.inner_text("#remote") and "claude.ai/code" in page.inner_text("#messages")
        page.screenshot(path=os.path.join(out_dir, "11-phone.png"))

        browser.close()
    engine.shutdown()
    if errors:
        print("page errors:", errors)
        sys.exit(1)
    print("ui check passed; screenshots in", out_dir)


if __name__ == "__main__":
    main()
