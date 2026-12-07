#!/usr/bin/env python3
"""End-to-end test of Peanut's engine with a fake `claude` (no account or network needed).

Run: python3 tests/peanut/test_engine.py
"""

import json
import os
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PEANUT = os.path.join(REPO, "system_files/usr/share/peanutos/peanut")


def setup_home():
    home = tempfile.mkdtemp(prefix="peanut-test-")
    os.environ["HOME"] = home
    os.environ["XDG_DATA_HOME"] = os.path.join(home, ".local/share")
    os.environ["XDG_RUNTIME_DIR"] = os.path.join(home, "run")
    os.makedirs(os.environ["XDG_RUNTIME_DIR"], mode=0o700)
    os.environ.pop("CLAUDE_CONFIG_DIR", None)
    bin_dir = os.path.join(home, ".local/bin")
    os.makedirs(bin_dir)
    shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_claude.py"), os.path.join(bin_dir, "claude"))
    os.chmod(os.path.join(bin_dir, "claude"), 0o755)
    return home


class Recorder:
    def __init__(self):
        self.events = queue.Queue()
        self.seen = []

    def __call__(self, event):
        self.events.put(event)

    def wait(self, kind, timeout=20, where=None):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                ev = self.events.get(timeout=max(0.05, deadline - time.time()))
            except queue.Empty:
                break
            self.seen.append(ev)
            if ev.get("type") == kind and (where is None or where(ev)):
                return ev
        raise AssertionError(f"no {kind} event; saw {[e.get('type') for e in self.seen[-25:]]}; notices: {[e.get('text') for e in self.seen[-25:] if e.get('type') == 'notice']}")

    def drain_until(self, kind, timeout=20):
        """Every event up to and including the next one of this kind."""
        start = len(self.seen)
        self.wait(kind, timeout)
        return self.seen[start:]

    def drain(self):
        out = []
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                return out


def main():
    home = setup_home()
    sys.path.insert(0, PEANUT)
    import peanut_core

    rec = Recorder()
    engine = peanut_core.Peanut(rec)

    # 1. Setup state: installed, signed in, plan detected
    engine.handle({"type": "hello"})
    state = rec.wait("state")
    assert state["setup"]["installed"] and state["setup"]["signed_in"], state["setup"]
    assert state["setup"]["plan"] == "Max plan", state["setup"]
    print("ok  setup state:", state["setup"]["plan"])

    # 2. Ask mode: approval card, allow, streamed answer
    engine.handle({"type": "send", "text": "What's in my home folder?", "mode": "ask"})
    rec.wait("turn_start")
    delta = rec.wait("text_delta")
    assert delta["seg"] == "1:0", delta
    tool = rec.wait("tool_start", where=lambda e: not e.get("pending"))
    assert tool["title"] == "List the files in your home folder" and tool["detail"] == "ls -la ~", tool
    ask = rec.wait("approval")
    assert ask["title"] == "List the files in your home folder" and ask["detail"] == "ls -la ~" and not ask["risky"], ask
    engine.handle({"type": "approval_reply", "id": ask["id"], "allow": True})
    rec.wait("approval_done", where=lambda e: e["allowed"])
    end_tool = rec.wait("tool_end")
    assert end_tool["ok"] and "Games" in end_tool["output"], end_tool
    final = rec.wait("text_final", where=lambda e: e["seg"] == "2:0")
    assert "Games" in final["text"], final
    end = rec.wait("turn_end")
    assert end["ok"] and end["session"], end
    session = end["session"]
    convs = rec.wait("conversations")
    assert convs["conversations"][0]["id"] == session and convs["current"] == session, convs
    assert convs["conversations"][0]["title"] == "What's in my home folder?", convs
    print("ok  ask mode turn, approval allowed, session", session[:8])

    # 3. Same chat, deny this time (and the session is resumed)
    engine.handle({"type": "send", "text": "Again please", "mode": "ask"})
    ask = rec.wait("approval")
    engine.handle({"type": "approval_reply", "id": ask["id"], "allow": False})
    end_tool = rec.wait("tool_end")
    assert not end_tool["ok"], end_tool
    end = rec.wait("turn_end")
    assert end["ok"] and end["session"] == session, end
    print("ok  approval denied, same session resumed")

    # 4. "Always allow in this chat" covers the next ls
    engine.handle({"type": "send", "text": "Once more", "mode": "ask"})
    ask = rec.wait("approval")
    engine.handle({"type": "approval_reply", "id": ask["id"], "allow": True, "always": True})
    rec.wait("turn_end")
    engine.handle({"type": "send", "text": "And one more time", "mode": "ask"})
    end_tool = rec.wait("tool_end")
    assert end_tool["ok"] and not any(e.get("type") == "approval" for e in rec.seen[-12:]), "should not ask again"
    rec.wait("turn_end")
    print("ok  always allow in this chat")

    # 5. Look mode blocks without asking
    engine.handle({"type": "new_chat"})
    rec.wait("history")
    engine.handle({"type": "send", "text": "Look only", "mode": "look"})
    note = rec.wait("notice")
    assert "Look mode" in note["text"], note
    end_tool = rec.wait("tool_end")
    assert not end_tool["ok"] and "Look mode" in end_tool["output"], end_tool
    end = rec.wait("turn_end")
    assert end["session"] != session, "new chat should get a new session"
    look_session = end["session"]
    assert not any(e.get("type") == "approval" for e in rec.seen[-20:])
    print("ok  look mode denies without asking")

    # 6. Reopen the first chat from its transcript
    engine.handle({"type": "open_chat", "id": session})
    hist = rec.wait("history")
    kinds = [i["kind"] for i in hist["items"]]
    assert kinds[:4] == ["user", "assistant", "tool", "assistant"], kinds
    assert hist["items"][2]["ok"] and "Games" in hist["items"][2]["output"], hist["items"][2]
    print("ok  history reloads:", kinds[:6], "...")

    # 7. Stop while it's working
    engine.handle({"type": "new_chat"})
    rec.wait("history")
    engine.handle({"type": "send", "text": "slow task", "mode": "ask"})
    rec.wait("tool_start", where=lambda e: not e.get("pending"))
    engine.handle({"type": "stop"})
    end = rec.wait("turn_end", timeout=20)
    assert not end["ok"] and end["error"] == "Stopped.", end
    print("ok  stop")

    # 8. Errors become friendly
    engine.handle({"type": "new_chat"})
    rec.wait("history")
    engine.handle({"type": "send", "text": "this will fail", "mode": "ask"})
    end = rec.wait("turn_end")
    assert not end["ok"] and "isn't signed in" in end["error"], end
    print("ok  sign-in error:", end["error"])

    # 9. Delete a chat (and its transcript)
    path = peanut_core.transcript_path(look_session)
    assert path and os.path.exists(path)
    engine.handle({"type": "delete_chat", "id": look_session})
    convs = rec.wait("conversations", where=lambda e: all(c["id"] != look_session for c in e["conversations"]))
    assert not os.path.exists(path)
    print("ok  delete chat")

    # 10. Models and effort
    def last_args():
        with open(os.path.join(home, "fake-claude-args.json")) as f:
            return json.load(f)

    def flag(args, name):
        return args[args.index(name) + 1] if name in args else None

    assert [m["id"] for m in state["models"]][:2] == ["default", "claude-opus-5-5"], state["models"][:2]
    assert state["settings"]["model"] == "default" and state["settings"]["effort"] == "", state["settings"]
    engine.handle({"type": "new_chat"})
    rec.wait("history")
    engine.handle({"type": "send", "text": "quick one", "mode": "ask"})
    assert rec.wait("turn_end")["ok"]
    assert engine.settings["default_is"] == "Opus 5.5", engine.settings  # learned from the first turn's init
    args = last_args()
    assert flag(args, "--model") == "default" and "--effort" not in args, args
    print("ok  default model named, no effort flag:", engine.settings["default_is"])

    # The final text of a reply that thought first lands in the segment it streamed into (not a second copy)
    engine.handle({"type": "send", "text": "think first", "mode": "ask"})
    events = rec.drain_until("turn_end")
    streamed = {e["seg"] for e in events if e["type"] == "text_delta"}
    finals = [e["seg"] for e in events if e["type"] == "text_final"]
    assert streamed == {"1:1"} and finals == ["1:1"], (streamed, finals)
    print("ok  reply after thinking shown once")

    engine.handle({"type": "set_model", "model": "claude-fable-5-2"})
    assert rec.wait("settings")["settings"]["model"] == "default", "credits model needs a yes first"
    engine.handle({"type": "set_model", "model": "claude-fable-5-2", "confirm_credits": True})
    assert rec.wait("settings")["settings"]["model"] == "claude-fable-5-2"
    engine.handle({"type": "set_model", "model": "-p"})
    assert "isn't a model name" in rec.wait("notice")["text"]
    assert rec.wait("settings")["settings"]["model"] == "claude-fable-5-2"
    engine.handle({"type": "set_effort", "effort": "ultra"})
    engine.handle({"type": "set_effort", "effort": "max"})
    assert rec.wait("settings")["settings"]["effort"] == "max"
    print("ok  credits model needs a yes, bad names and levels refused")

    engine.handle({"type": "set_model", "model": "claude-opus-4-6"})
    rec.wait("settings")
    os.environ["CLAUDE_CODE_EFFORT_LEVEL"] = "low"
    engine.handle({"type": "send", "text": "quick again", "mode": "ask"})
    assert rec.wait("turn_end")["ok"]
    args = last_args()
    assert flag(args, "--model") == "claude-opus-4-6" and flag(args, "--effort") == "max", args
    assert flag(args, "--resume"), "same chat should resume"
    assert "CLAUDE_CODE_EFFORT_LEVEL" not in engine.claude_env()
    os.environ.pop("CLAUDE_CODE_EFFORT_LEVEL")
    engine.handle({"type": "set_model", "model": "claude-haiku-4-5"})
    rec.wait("settings")
    engine.handle({"type": "send", "text": "quick haiku", "mode": "ask"})
    assert rec.wait("turn_end")["ok"]
    args = last_args()
    assert flag(args, "--model") == "claude-haiku-4-5" and "--effort" not in args, args
    print("ok  model and effort flags (none for a model without effort)")

    engine.handle({"type": "set_model", "model": "claude-opus-4-8"})
    rec.wait("settings")
    engine.handle({"type": "send", "text": "quick fallback", "mode": "ask"})
    warn = rec.wait("notice", where=lambda e: e.get("level") == "warn")
    assert warn["text"].startswith("Opus 5.5 is answering instead of Opus 4.8"), warn
    rec.wait("turn_end")
    print("ok  fallback noticed:", warn["text"][:60], "…")

    with open(os.path.join(home, ".local/share/peanut/settings.json"), "w") as f:
        json.dump({"mode": "auto", "model": "opus", "effort": "huge"}, f)
    old = peanut_core.Peanut(lambda ev: None)
    assert old.settings["model"] == "claude-opus-5-5" and old.settings["effort"] == "" and old.settings["mode"] == "auto", old.settings
    old.shutdown()
    print("ok  settings from the first Peanut carried over")

    # 11. Roblox Studio: Peanut connects to Studio's MCP server while Studio is open
    title, _ = peanut_core.describe_tool("mcp__roblox_studio__script_read", {"path": "game.ServerScriptService.Main"})
    assert title == "Read a script in Roblox Studio", title
    ask = peanut_core.describe_request("mcp__roblox_studio__execute_luau", {"code": "print(workspace.Name)"})
    assert ask == ("Run Luau code in Roblox Studio", "print(workspace.Name)", False), ask
    assert peanut_core.describe_request("mcp__roblox_studio__upload_image", {})[2], "uploads reach outside the place"

    version = os.path.join(home, ".var/app/org.vinegarhq.Vinegar/data/vinegar/versions/version-test")
    os.makedirs(version)
    open(os.path.join(version, "StudioMCP.exe"), "w").close()
    helper = os.path.join(home, "studio-mcp")
    with open(helper, "w") as f:
        f.write("#!/bin/sh\nexit 0\n")
    os.chmod(helper, 0o755)
    peanut_core.STUDIO_MCP = helper

    def studio_server(args):
        return json.loads(flag(args, "--mcp-config"))["mcpServers"].get("roblox_studio")

    engine.handle({"type": "send", "text": "quick, no studio yet", "mode": "ask"})
    rec.wait("turn_end")
    assert studio_server(last_args()) is None, "Studio isn't open"
    # A stand-in Studio: a process whose program name is RobloxStudioBeta.exe, as under Wine.
    studio = subprocess.Popen(["Z:\\home\\peanut\\version-test\\RobloxStudioBeta.exe", "120"], executable="sleep")
    try:
        engine.handle({"type": "send", "text": "quick, studio is open", "mode": "ask"})
        note = rec.wait("notice", where=lambda e: "Roblox Studio" in e["text"])
        assert note["level"] == "info" and "connected" in note["text"], note
        rec.wait("turn_end")
        args = last_args()
        assert studio_server(args) == {"type": "stdio", "command": helper, "args": []}, studio_server(args)
        assert "mcp__roblox_studio__script_read" in flag(args, "--allowedTools")
        assert "mcp__roblox_studio__multi_edit" not in flag(args, "--allowedTools"), "edits ask first"
        engine.handle({"type": "send", "text": "quick, still open", "mode": "ask"})
        rec.wait("turn_end")
        assert not [e for e in rec.seen[-8:] if e.get("type") == "notice"], "say 'connected' only once"
        os.environ["FAKE_MCP_FAILED"] = "roblox_studio"
        engine.handle({"type": "send", "text": "quick, broken", "mode": "ask"})
        warn = rec.wait("notice", where=lambda e: "Roblox Studio" in e["text"])
        assert warn["level"] == "warn" and "Enable Studio as MCP server" in warn["text"], warn
        rec.wait("turn_end")
        os.environ.pop("FAKE_MCP_FAILED")
    finally:
        studio.kill()
        studio.wait()
    print("ok  Roblox Studio connects while it's open, says so once, explains a failure")

    # 12. Attachments: dropped contents are saved, files by path are checked, pictures go to Claude directly
    import base64 as b64
    pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/58BAwAI/AL+hc2rNAAAAABJRU5ErkJggg=="
    engine.handle({"type": "upload", "name": "../../evil name?.png", "data": pixel})
    shot = rec.wait("attached")["files"][0]
    assert shot["kind"] == "image" and shot["name"] == "evil name_.png", shot
    assert shot["path"].startswith(os.path.join(home, ".local/share/peanut/attachments/")), shot["path"]
    assert open(shot["path"], "rb").read() == b64.b64decode(pixel)
    engine.handle({"type": "upload", "name": "evil name?.png", "data": pixel})
    assert rec.wait("attached")["files"][0]["name"] == "evil name_ (2).png", "no overwriting"
    notes = os.path.join(home, "notes.md")
    with open(notes, "w") as f:
        f.write("# Notes\n")
    engine.handle({"type": "attach_paths", "paths": [notes, os.path.join(home, "nope.txt")]})
    assert rec.wait("attached")["files"][0]["kind"] == "markdown"
    assert "Couldn't attach" in rec.wait("notice")["text"]
    engine.handle({"type": "new_chat"})
    rec.wait("history")
    engine.handle({"type": "send", "text": "quick, what's in these?", "mode": "ask", "attachments": [shot["path"], notes]})
    rec.wait("turn_end")
    with open(os.path.join(home, "fake-claude-input.json")) as f:
        sent = json.load(f)
    assert [b["type"] for b in sent] == ["image", "text", "text"], sent
    assert sent[0]["source"] == {"type": "base64", "media_type": "image/png", "data": pixel}
    assert sent[1]["text"] == "quick, what's in these?" and notes in sent[2]["text"], sent
    attach_session = engine.current
    engine.handle({"type": "open_chat", "id": attach_session})
    item = rec.wait("history")["items"][0]
    assert item["text"] == "quick, what's in these?" and [f["name"] for f in item["files"]] == ["evil name_.png", "notes.md"], item
    print("ok  attachments: saved safely, pictures sent directly, files listed, shown again in history")

    # 13. Pictures from tools reach the chat; the show tool previews files
    engine.handle({"type": "send", "text": "take a picture", "mode": "ask"})
    end_tool = rec.wait("tool_end")
    assert end_tool["image"] == "data:image/png;base64," + pixel, end_tool
    rec.wait("turn_end")
    page = os.path.join(home, "app.html")
    with open(page, "w") as f:
        f.write("<h1>Hi</h1>")

    def ask_socket(request):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.connect(engine.socket_path)
            sock.sendall((json.dumps(request) + "\n").encode())
            return json.loads(sock.makefile().readline())

    answer = ask_socket({"type": "show", "path": page, "title": "My app"})
    shown = rec.wait("preview")
    assert shown["kind"] == "html" and shown["title"] == "My app" and shown["from_tool"], shown
    assert "next to the chat" in answer["text"], answer
    assert engine.preview_allowed(shown["url"]) and engine.preview_allowed(shown["url"] + "#top")
    assert not engine.preview_allowed("file://" + notes), "only what was shown"
    ask_socket({"type": "show", "path": notes})
    assert rec.wait("preview")["text"] == "# Notes\n"
    assert "no file" in ask_socket({"type": "show", "path": "/nope"})["text"]
    print("ok  screenshots in the chat; show previews pages and documents, only those load")

    # 14. On your phone: Remote Control in a terminal; Peanut won't send into that chat meanwhile
    fake_bin = os.path.join(home, "bin")
    os.makedirs(fake_bin, exist_ok=True)
    with open(os.path.join(fake_bin, "konsole"), "w") as f:
        f.write('#!/bin/sh\nprintf "%s\\n" "$@" > "$HOME/konsole-args"\nexec sleep 30\n')
    os.chmod(os.path.join(fake_bin, "konsole"), 0o755)
    os.environ["PATH"] = fake_bin + ":" + os.environ["PATH"]
    engine.handle({"type": "continue_elsewhere"})
    opened = rec.wait("remote")
    assert opened["open"] and opened["session"] == attach_session and opened["name"].startswith("Peanut: "), opened
    for _ in range(50):
        if os.path.exists(os.path.join(home, "konsole-args")):
            break
        time.sleep(0.1)
    with open(os.path.join(home, "konsole-args")) as f:
        args = f.read().splitlines()
    assert args[:5] == ["--separate", "--hide-menubar", "--workdir", engine.workspace, "-e"], args[:5]
    assert args[6:10] == ["--resume", attach_session, "--remote-control", opened["name"]], args[6:10]
    assert "--mcp-config" in args and flag(args, "--model") == engine.settings["model"], args
    engine.handle({"type": "send", "text": "quick", "mode": "ask"})
    blocked = rec.wait("turn_end")
    assert not blocked["ok"] and "open on your phone" in blocked["error"], blocked
    engine.remote[attach_session].kill()
    closed = rec.wait("remote", where=lambda e: not e["open"])
    assert closed["session"] == attach_session
    rec.wait("history")  # it reloads the chat to show what happened on the phone
    print("ok  on your phone: opens Remote Control for this chat, blocks sending until it's closed")

    # 15. Mouse and keyboard: requests from the computer tool reach the controller; KDE's token stays private
    import peanut_computer

    class FakePortal:
        session = None

        def open(self, token):
            self.session = "/s"
            self.calls = [("open", token)]
            return [{"node": 7, "x": 0, "y": 0, "w": 1000, "h": 500}], "kde-token"

        def close(self):
            self.session = None

        def __getattr__(self, name):
            return lambda *args: self.calls.append((name, *args))

    engine.computer = peanut_computer.Computer(engine._rd_token, engine._save_rd_token, portal_factory=FakePortal, sleep=lambda _s: None)
    answer = ask_socket({"type": "computer", "action": "click", "x": 50, "y": 25, "image_w": 100, "image_h": 50})
    assert answer == {"ok": True, "text": "Click at (50, 25)."}, answer
    assert engine.computer.portal.calls[:2] == [("open", ""), ("move", 7, 500.0, 250.0)], engine.computer.portal.calls
    assert engine.settings["remote_desktop_token"] == "kde-token" and "remote_desktop_token" not in engine.state_event()["settings"]
    assert not ask_socket({"type": "computer", "action": "click", "x": 500, "y": 25, "image_w": 100, "image_h": 50})["ok"]
    with engine.lock:
        engine.turn = {"stopped": False, "mode": "look"}
    assert "isn't allowed" in ask_socket({"type": "computer", "action": "key", "keys": "enter"})["text"]
    with engine.lock:
        engine.turn = None
    assert peanut_core.describe_request("mcp__peanutos__computer", {"action": "type", "text": "hello"}) == ("Type “hello”", "hello", False)
    assert peanut_core.describe_tool("mcp__peanutos__computer", {"action": "click", "x": 3, "y": 4})[0] == "Clicked at (3, 4) on the screen"
    print("ok  mouse and keyboard: reach the controller, never in Look mode, token kept from the window")

    # 16. Signed out shows setup
    os.environ["FAKE_CLAUDE_LOGGED_OUT"] = "1"
    engine.handle({"type": "hello"})
    state = rec.wait("state")
    assert state["setup"]["installed"] and not state["setup"]["signed_in"], state["setup"]
    print("ok  signed-out state")

    engine.shutdown()
    shutil.rmtree(home, ignore_errors=True)
    print("all engine tests passed")


if __name__ == "__main__":
    main()
