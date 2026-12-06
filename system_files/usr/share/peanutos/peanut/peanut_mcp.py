#!/usr/bin/env python3
"""PeanutOS tools for Peanut: an MCP server that Claude Code starts for each Peanut turn.

Tools
  approve          Claude Code's permission prompts: asks you in the Peanut window
  screenshot       a picture of your screen, so Claude can see what you see
  peanutos_status  PeanutOS version, pending update, memory and disk space
  peanutos_update  check for a newer PeanutOS, or download it (asks for your password)
  open_app         open an app, a file or a web page
  show             show a file in Peanut's window: pictures in the chat, pages and documents beside it
  computer         click, type, scroll and press keys (through KDE's remote control permission)

Speaks MCP (newline-delimited JSON-RPC 2.0) on stdin/stdout. Standard library only, plus GdkPixbuf
to shrink screenshots.
"""

import base64
import configparser
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

SERVER_INFO = {"name": "peanutos", "version": "1.0.0"}
DEFAULT_PROTOCOL = "2025-06-18"
APPROVAL_SOCKET = os.environ.get("PEANUT_SOCKET", "")
IMAGE_REF_PREFIXES = (
    "ostree-image-signed:docker://",
    "ostree-unverified-image:docker://",
    "ostree-unverified-registry:",
    "ostree-remote-image:",
    "docker://",
)

_out_lock = threading.Lock()


def send(message):
    data = json.dumps(message, separators=(",", ":"))
    with _out_lock:
        sys.stdout.write(data + "\n")
        sys.stdout.flush()


def text(value):
    return {"type": "text", "text": value}


def run(cmd, timeout=60):
    """Run a command, return (exit code, combined output)."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return proc.returncode, (proc.stdout + proc.stderr).strip()
    except FileNotFoundError:
        return 127, f"{cmd[0]} is not installed"
    except subprocess.TimeoutExpired:
        return 124, f"{cmd[0]} took longer than {timeout} seconds"


# --- approve ------------------------------------------------------------------------

def ask_peanut(request):
    """Send one question to the Peanut window and wait for the answer."""
    if not APPROVAL_SOCKET:
        return {"behavior": "deny", "message": "Peanut isn't open to ask the user, so this was blocked."}
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.connect(APPROVAL_SOCKET)
            sock.sendall((json.dumps(request) + "\n").encode())
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buf += chunk
        answer = json.loads(buf.decode() or "{}")
        return answer if isinstance(answer, dict) else {}
    except (OSError, ValueError):
        return {"behavior": "deny", "message": "Peanut couldn't ask the user, so this was blocked."}


def tool_approve(args):
    tool_input = args.get("input")
    if not isinstance(tool_input, dict):
        tool_input = args.get("tool_input") if isinstance(args.get("tool_input"), dict) else {}
    request = {
        "type": "approval",
        "tool_name": str(args.get("tool_name") or args.get("toolName") or ""),
        "input": tool_input,
        "tool_use_id": str(args.get("tool_use_id") or ""),
    }
    answer = ask_peanut(request)
    if answer.get("behavior") == "allow":
        result = {"behavior": "allow"}
        # Older Claude Code versions want the input echoed back; skip it for very large inputs.
        if len(json.dumps(tool_input)) < 30000:
            result["updatedInput"] = tool_input
    else:
        result = {"behavior": "deny", "message": str(answer.get("message") or "The user said no.")}
    return [text(json.dumps(result))], False


# --- screenshot -----------------------------------------------------------------------

def shrink_image(path, max_width):
    """Scale a PNG down to max_width (keeping its shape) and return (bytes, mime, w, h, orig_w, orig_h)."""
    try:
        import gi

        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
        width, height = pixbuf.get_width(), pixbuf.get_height()
        if width > max_width:
            new_h = max(1, round(height * max_width / width))
            pixbuf = pixbuf.scale_simple(max_width, new_h, GdkPixbuf.InterpType.BILINEAR)
        if pixbuf.get_has_alpha():
            pixbuf = pixbuf.composite_color_simple(
                pixbuf.get_width(), pixbuf.get_height(), GdkPixbuf.InterpType.NEAREST, 255, 8, 0xFFFFFF, 0xFFFFFF
            )
        ok, data = pixbuf.save_to_bufferv("jpeg", ["quality"], ["82"])
        if ok:
            return bytes(data), "image/jpeg", pixbuf.get_width(), pixbuf.get_height(), width, height
    except Exception:
        pass
    with open(path, "rb") as f:
        return f.read(), "image/png", 0, 0, 0, 0


def screen_file():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    return os.path.join(runtime, "peanut", "screen.json")


def save_screen(width, height):
    """Remember the size of the last whole-screen picture Claude saw: clicks use its pixels."""
    try:
        os.makedirs(os.path.dirname(screen_file()), mode=0o700, exist_ok=True)
        with open(screen_file(), "w") as f:
            json.dump({"w": width, "h": height, "time": time.time()}, f)
    except OSError:
        pass


def load_screen():
    try:
        with open(screen_file()) as f:
            info = json.load(f)
        return info if info.get("w") and info.get("h") else None
    except (OSError, ValueError):
        return None


def tool_screenshot(args):
    try:
        max_width = int(args.get("max_width") or 1568)
    except (TypeError, ValueError):
        max_width = 1568
    max_width = max(400, min(max_width, 2560))
    which = str(args.get("area") or "screen")
    flag = {"window": "--activewindow", "monitor": "--current"}.get(which, "--fullscreen")
    runtime = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    fd, path = tempfile.mkstemp(prefix="peanut-shot-", suffix=".png", dir=runtime)
    os.close(fd)
    try:
        code, output = run(["spectacle", "--background", "--nonotify", flag, "--output", path], timeout=30)
        if code != 0 or not os.path.getsize(path):
            return [text(f"Couldn't take a screenshot: {output or 'spectacle failed'}")], True
        data, mime, w, h, ow, oh = shrink_image(path, max_width)
        if which == "screen":
            if not w:
                w, h = png_size(data)
            if w and h:
                save_screen(w, h)
        note = f"Screenshot ({which})" + (f", {w}x{h} scaled from {ow}x{oh}" if ow else (f", {w}x{h}" if w else "")) + "."
        return [{"type": "image", "data": base64.b64encode(data).decode(), "mimeType": mime}, text(note)], False
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


# --- PeanutOS status and updates -------------------------------------------------------

def os_release():
    info = {}
    try:
        with open("/etc/os-release") as f:
            for line in f:
                key, sep, value = line.strip().partition("=")
                if sep:
                    info[key] = value.strip().strip('"')
    except OSError:
        pass
    return info


def deployments():
    code, output = run(["rpm-ostree", "status", "--json"], timeout=30)
    if code != 0:
        return []
    try:
        return json.loads(output).get("deployments", [])
    except ValueError:
        return []


def image_name(ref):
    for prefix in IMAGE_REF_PREFIXES:
        if ref.startswith(prefix):
            ref = ref[len(prefix):]
            break
    if ref.startswith("ostree-remote-image:"):
        ref = ref.split("docker://", 1)[-1]
    return ref


def describe(dep):
    ref = image_name(dep.get("container-image-reference", "") or "")
    version = dep.get("version") or "unknown version"
    when = dep.get("timestamp")
    date = time.strftime("%b %d, %Y", time.localtime(when)) if isinstance(when, (int, float)) else ""
    return f"{ref or 'PeanutOS'} ({version}{', built ' + date if date else ''})"


def tool_status(_args):
    rel = os_release()
    lines = [f"System: {rel.get('PRETTY_NAME', 'PeanutOS')}, kernel {os.uname().release}"]
    deps = deployments()
    booted = next((d for d in deps if d.get("booted")), None)
    staged = next((d for d in deps if d.get("staged")), None)
    rollback = next((d for d in deps if not d.get("booted") and not d.get("staged")), None)
    if booted:
        lines.append(f"Running: {describe(booted)}")
    if staged:
        lines.append(f"Update ready: {describe(staged)}. It starts the next time the PC restarts.")
    else:
        lines.append("No update is waiting for a restart.")
    if rollback:
        lines.append(f"Previous version (pick it in the boot menu to go back): {describe(rollback)}")
    try:
        with open("/proc/meminfo") as f:
            mem = {k: int(v.split()[0]) for k, v in (line.split(":", 1) for line in f if ":" in line)}
        lines.append(f"Memory: {mem.get('MemAvailable', 0) / 1048576:.1f} GB free of {mem.get('MemTotal', 0) / 1048576:.1f} GB")
    except (OSError, ValueError):
        pass
    home = os.path.expanduser("~")
    usage = shutil.disk_usage(home)
    lines.append(f"Disk (home): {usage.free / 1e9:.0f} GB free of {usage.total / 1e9:.0f} GB")
    code, gpus = run(["sh", "-c", "lspci 2>/dev/null | grep -E 'VGA|3D|Display' | cut -d: -f3-"], timeout=10)
    if code == 0 and gpus:
        lines.append("Graphics: " + "; ".join(g.strip() for g in gpus.splitlines()))
    return [text("\n".join(lines))], False


def remote_digest(ref):
    code, output = run(["skopeo", "inspect", "--no-tags", f"docker://{ref}"], timeout=90)
    if code != 0:
        code, output = run(["skopeo", "inspect", f"docker://{ref}"], timeout=90)
    if code != 0:
        return None, None, output
    try:
        info = json.loads(output)
        return info.get("Digest"), info.get("Created"), ""
    except ValueError:
        return None, None, "skopeo gave an unreadable answer"


def tool_update(args):
    action = str(args.get("action") or "check")
    deps = deployments()
    booted = next((d for d in deps if d.get("booted")), None)
    staged = next((d for d in deps if d.get("staged")), None)
    if action == "check":
        if staged:
            return [text(f"An update is already downloaded: {describe(staged)}. Restart the PC to use it.")], False
        if not booted or not booted.get("container-image-reference"):
            return [text("Couldn't tell which PeanutOS image this PC follows.")], True
        ref = image_name(booted["container-image-reference"])
        digest, created, error = remote_digest(ref)
        if not digest:
            return [text(f"Couldn't reach the update server for {ref}: {error[:300]}")], True
        if digest == booted.get("container-image-reference-digest"):
            return [text(f"PeanutOS is up to date ({describe(booted)}).")], False
        built = f", built {created[:10]}" if created else ""
        return [text(f"A newer PeanutOS is available ({ref}{built}). Use action 'install' to download it.")], False
    if action == "install":
        code, output = run(["pkexec", "bootc", "upgrade"], timeout=3600)
        tail = "\n".join(output.splitlines()[-25:])
        if code == 126:
            return [text("The password window was closed, so nothing was installed.")], True
        if code == 127 and not output.strip().startswith("bootc"):
            return [text(f"Couldn't get permission to update (wrong password, or not allowed): {tail}")], True
        if code != 0:
            return [text(f"The update didn't finish (exit {code}):\n{tail}")], True
        return [text(f"Done. The new PeanutOS starts the next time the PC restarts.\n{tail}")], False
    return [text("Unknown action. Use 'check' or 'install'.")], True


# --- open_app ------------------------------------------------------------------------------

def desktop_dirs():
    data_home = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    dirs = [data_home] + (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    dirs += [os.path.expanduser("~/.local/share/flatpak/exports/share"), "/var/lib/flatpak/exports/share"]
    seen, out = set(), []
    for d in dirs:
        path = os.path.join(d, "applications")
        if d and path not in seen and os.path.isdir(path):
            seen.add(path)
            out.append(path)
    return out


# Names people use for apps whose own names don't say it.
APP_ALIASES = {
    "roblox studio": "org.vinegarhq.Vinegar",
    "studio": "org.vinegarhq.Vinegar",
    "roblox": "org.vinegarhq.Sober",
    "roblox player": "org.vinegarhq.Sober",
}


def find_app(name):
    wanted = name.lower().strip()
    alias = APP_ALIASES.get(wanted)
    if alias:
        for folder in desktop_dirs():
            path = os.path.join(folder, alias + ".desktop")
            if os.path.isfile(path):
                parser = configparser.ConfigParser(interpolation=None, strict=False)
                try:
                    parser.read(path, encoding="utf-8")
                    return (3, path, parser["Desktop Entry"].get("Name", alias))
                except (configparser.Error, KeyError, UnicodeDecodeError):
                    return (3, path, alias)
    best = None
    for folder in desktop_dirs():
        for path in glob.glob(os.path.join(folder, "*.desktop")):
            parser = configparser.ConfigParser(interpolation=None, strict=False)
            try:
                parser.read(path, encoding="utf-8")
                entry = parser["Desktop Entry"]
            except (configparser.Error, KeyError, UnicodeDecodeError):
                continue
            if entry.get("NoDisplay", "false").lower() == "true" or entry.get("Type", "") != "Application":
                continue
            app_id = os.path.basename(path)
            names = [entry.get("Name", ""), entry.get("GenericName", ""), app_id.rsplit(".desktop", 1)[0]]
            keywords = entry.get("Keywords", "")
            score = 0
            for n in names:
                low = n.lower()
                if low == wanted:
                    score = max(score, 3)
                elif low and (wanted in low or low in wanted):
                    score = max(score, 2)
            if not score and (wanted in keywords.lower() or (len(wanted) > 3 and wanted in entry.get("Comment", "").lower())):
                score = 1
            if score and (best is None or score > best[0]):
                best = (score, path, entry.get("Name", app_id))
    return best


def launch(cmd):
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def tool_open_app(args):
    target = str(args.get("target") or "").strip()
    if not target:
        return [text("Say what to open: an app name, a file or a web address.")], True
    if re.match(r"^[a-z][a-z0-9+.-]*://", target, re.I) or target.startswith("mailto:"):
        launch(["xdg-open", target])
        return [text(f"Opened {target}")], False
    path = os.path.expanduser(target)
    if os.path.exists(path):
        launch(["xdg-open", path])
        return [text(f"Opened {path}")], False
    found = find_app(target)
    if not found:
        return [text(f"Couldn't find an app called '{target}'. It may not be installed.")], True
    _, desktop_file, name = found
    if shutil.which("gio"):
        launch(["gio", "launch", desktop_file])
    else:
        launch(["kioclient", "exec", desktop_file])
    return [text(f"Opened {name} ({os.path.basename(desktop_file)})")], False


def png_size(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    return 0, 0


# --- computer: mouse and keyboard ---------------------------------------------------------------

POINTER_ACTIONS = ("click", "double_click", "right_click", "middle_click", "move", "drag", "scroll")


def tool_computer(args):
    action = str(args.get("action") or "")
    screen = load_screen()
    if action in POINTER_ACTIONS and not screen:
        shot, failed = tool_screenshot({"area": "screen"})
        if failed:
            return shot, True
        return [text("Nothing happened yet: here's the screen. Use coordinates from this picture.")] + shot, True
    request = {"type": "computer", **{k: v for k, v in args.items() if k != "type"}}
    if screen:
        request.update(image_w=screen["w"], image_h=screen["h"])
    answer = ask_peanut(request)
    if not answer.get("ok"):
        return [text(answer.get("text") or answer.get("message") or "That didn't work.")], True
    time.sleep(0.7)  # let the screen catch up, then show Claude what happened
    shot, failed = tool_screenshot({"area": "screen"})
    return [text(answer.get("text", "Done."))] + ([] if failed else shot), False


# --- show ----------------------------------------------------------------------------------------

def tool_show(args):
    path = os.path.expanduser(str(args.get("path") or "").strip())
    if not path:
        return [text("Say which file to show, by its full path.")], True
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        return [text(f"There's no file at {path}.")], True
    answer = ask_peanut({"type": "show", "path": path, "title": str(args.get("title") or "")})
    if answer.get("text"):
        return [text(answer["text"])], False
    return [text(answer.get("message") or "Peanut's window isn't open, so nothing was shown.")], True


# --- MCP plumbing ----------------------------------------------------------------------------

TOOLS = {
    "approve": {
        "handler": tool_approve,
        "description": "Peanut's permission prompt. Claude Code calls this itself when an action needs the user's OK; don't call it directly.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "tool_name": {"type": "string"},
                "input": {"type": "object"},
                "tool_use_id": {"type": "string"},
            },
            "additionalProperties": True,
        },
    },
    "screenshot": {
        "handler": tool_screenshot,
        "description": "Take a screenshot of the user's screen and look at it. Use it when seeing the screen helps the task, not just because you can.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "area": {"type": "string", "enum": ["screen", "monitor", "window"], "description": "screen: everything; monitor: the screen with the mouse; window: the active window"},
                "max_width": {"type": "integer", "description": "Scale the picture down to this width in pixels (default 1568)"},
            },
        },
    },
    "peanutos_status": {
        "handler": tool_status,
        "description": "PeanutOS version, whether an update is waiting for a restart, the previous version, memory, disk space and graphics card.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "peanutos_update": {
        "handler": tool_update,
        "description": "Check for a newer PeanutOS ('check'), or download and stage it ('install', shows a password window). The new version starts after a restart.",
        "inputSchema": {
            "type": "object",
            "properties": {"action": {"type": "string", "enum": ["check", "install"]}},
            "required": ["action"],
        },
    },
    "show": {
        "handler": tool_show,
        "description": (
            "Show a file to the person in Peanut's window. Pictures (PNG, JPEG, GIF, WebP) appear in the chat. "
            "Web pages (.html), SVG drawings, Markdown and text files open in a preview panel next to the chat, "
            "where an HTML page runs like a small app (it may load scripts from cdnjs.cloudflare.com or "
            "cdn.jsdelivr.net). Use it after you make something they should see: a chart, a page, a little app, "
            "a document. PDFs and other files open in their own app instead."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Full path of the file"},
                "title": {"type": "string", "description": "Short title for the preview (default: the file name)"},
            },
            "required": ["path"],
        },
    },
    "computer": {
        "handler": tool_computer,
        "description": (
            "Use the mouse and keyboard on the person's screen, for things you can't do with commands, files or "
            "another tool. Take a screenshot (area 'screen') first and give x and y in that picture's pixels; each "
            "action answers with a fresh screenshot. Actions: click, double_click, right_click, middle_click, move "
            "(x, y); drag (x, y to to_x, to_y); scroll (x, y, direction up/down/left/right, amount in steps); type "
            "(text); key (keys like 'ctrl+s', 'alt+tab', 'enter', 'super'). The first time, KDE asks the person to "
            "allow remote control. Never type passwords or payment details."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["click", "double_click", "right_click", "middle_click", "move", "drag", "scroll", "type", "key"]},
                "x": {"type": "number"}, "y": {"type": "number"},
                "to_x": {"type": "number"}, "to_y": {"type": "number"},
                "direction": {"type": "string", "enum": ["up", "down", "left", "right"]},
                "amount": {"type": "integer", "description": "Scroll steps (default 3)"},
                "text": {"type": "string"},
                "keys": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    "open_app": {
        "handler": tool_open_app,
        "description": "Open an app by name (like 'Firefox', 'Steam' or 'Dolphin'), a file or folder path, or a web address.",
        "inputSchema": {
            "type": "object",
            "properties": {"target": {"type": "string"}},
            "required": ["target"],
        },
    },
}


def call_tool(msg_id, params):
    name = params.get("name", "")
    tool = TOOLS.get(name)
    if not tool:
        send({"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32602, "message": f"Unknown tool: {name}"}})
        return
    try:
        content, is_error = tool["handler"](params.get("arguments") or {})
    except Exception as exc:  # report, don't crash the server
        content, is_error = [text(f"{name} failed: {exc}")], True
    send({"jsonrpc": "2.0", "id": msg_id, "result": {"content": content, "isError": is_error}})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict) or "method" not in msg:
            continue
        method, msg_id, params = msg["method"], msg.get("id"), msg.get("params") or {}
        if method == "initialize":
            send({
                "jsonrpc": "2.0",
                "id": msg_id,
                "result": {
                    "protocolVersion": params.get("protocolVersion") or DEFAULT_PROTOCOL,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": SERVER_INFO,
                },
            })
        elif method == "tools/list":
            tools = [{"name": n, "description": t["description"], "inputSchema": t["inputSchema"]} for n, t in TOOLS.items()]
            send({"jsonrpc": "2.0", "id": msg_id, "result": {"tools": tools}})
        elif method == "tools/call":
            threading.Thread(target=call_tool, args=(msg_id, params), daemon=True).start()
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": msg_id, "result": {}})
        elif msg_id is not None and not method.startswith("notifications/"):
            send({"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})


if __name__ == "__main__":
    main()
