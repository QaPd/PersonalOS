"""Peanut's engine: runs Claude Code for each message and turns its output into events for the window.

The window (peanut.py) sends it plain dicts through handle(), and gets events back through the emit
callback. Nothing here touches GTK, so it can be tested on its own (see tests/ in the repository).

How a turn runs
  claude -p --output-format stream-json ... [--resume <session>]   (one process per message)
  Claude Code asks for permission through the PeanutOS MCP server's `approve` tool, which reaches
  this process over a private Unix socket. Look/Ask/Auto map to Claude Code's plan/default/auto modes.
"""

import base64
import glob
import json
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
SYSTEM_PROMPT = os.path.join(HERE, "system-prompt.md")
MCP_SERVER = os.path.join(HERE, "peanut_mcp.py")
CLAUDE_APP_TOOL = "/usr/bin/peanutos-claude-app"
CLAUDE_INSTALL_URL = "https://claude.ai/install.sh"

MODES = {"look": "plan", "ask": "default", "auto": "auto"}

# Effort: how much thinking Claude puts into an answer. "" means the model's own default.
EFFORTS = ("low", "medium", "high", "xhigh", "max")
_NO_XHIGH = ("low", "medium", "high", "max")
# The models Peanut offers, by Claude Code's names for them (code.claude.com/docs/en/model-config,
# platform.claude.com/docs/en/about-claude/model-deprecations; checked December 2026). "efforts" are the
# levels the model takes (Claude Code runs a level it lacks as the next one down), "auto" is its own
# default level, and "credits" marks models that can be billed to usage credits instead of the plan.
MODEL_CHOICES = (
    {"id": "default", "label": "Default", "group": "", "efforts": EFFORTS, "auto": ""},
    {"id": "claude-opus-5-5", "label": "Opus 5.5", "group": "Newest", "efforts": EFFORTS, "auto": "medium"},
    {"id": "claude-sonnet-5-5", "label": "Sonnet 5.5", "group": "Newest", "efforts": EFFORTS, "auto": "medium"},
    {"id": "claude-haiku-5-5", "label": "Haiku 5.5", "group": "Newest", "efforts": EFFORTS, "auto": "medium"},
    {"id": "claude-fable-5-2", "label": "Fable 5.2", "group": "Newest", "efforts": EFFORTS, "auto": "medium", "credits": True},
    {"id": "opusplan", "label": "Opus plans, Sonnet does", "group": "Newest", "efforts": EFFORTS, "auto": ""},
    {"id": "claude-opus-5", "label": "Opus 5", "group": "Earlier versions", "efforts": EFFORTS, "auto": "high"},
    {"id": "claude-opus-4-8", "label": "Opus 4.8", "group": "Earlier versions", "efforts": EFFORTS, "auto": "high"},
    {"id": "claude-opus-4-7", "label": "Opus 4.7", "group": "Earlier versions", "efforts": EFFORTS, "auto": "xhigh"},
    {"id": "claude-opus-4-6", "label": "Opus 4.6", "group": "Earlier versions", "efforts": _NO_XHIGH, "auto": "high"},
    {"id": "claude-sonnet-5", "label": "Sonnet 5", "group": "Earlier versions", "efforts": EFFORTS, "auto": "high"},
    {"id": "claude-sonnet-4-6", "label": "Sonnet 4.6", "group": "Earlier versions", "efforts": _NO_XHIGH, "auto": "high"},
    {"id": "claude-haiku-4-5", "label": "Haiku 4.5", "group": "Earlier versions", "efforts": (), "auto": ""},
    {"id": "claude-fable-5-1", "label": "Fable 5.1", "group": "Earlier versions", "efforts": EFFORTS, "auto": "high", "credits": True},
    {"id": "claude-fable-5", "label": "Fable 5", "group": "Earlier versions", "efforts": EFFORTS, "auto": "high", "credits": True},
)
# Settings from the first Peanut, which only had the family names.
OLD_MODELS = {"": "default", "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}
# Any other model name you type: letters, digits and . _ : @ / - (no spaces, can't start with -), maybe [1m].
CUSTOM_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,99}(\[1m\])?")
PRE_ALLOWED = "mcp__peanutos__screenshot,mcp__peanutos__peanutos_status,mcp__peanutos__open_app,mcp__peanutos__show"

# Roblox Studio's built-in MCP server, reached through Vinegar's Wine (see /usr/bin/peanutos-roblox-studio-mcp).
# Peanut adds it to a turn while Studio is open. Tools that only look don't ask first.
STUDIO_MCP = "/usr/bin/peanutos-roblox-studio-mcp"
VINEGAR_VERSIONS = "~/.var/app/org.vinegarhq.Vinegar/data/vinegar/versions"
STUDIO_SERVER = "roblox_studio"
STUDIO_LOOK_TOOLS = (
    "list_roblox_studios", "set_active_studio", "get_studio_state", "script_read", "script_search",
    "script_grep", "search_game_tree", "inspect_instance", "get_console_output", "screen_capture",
    "search_asset", "skill", "http_get", "wait_job_finished",
)
# What each Studio tool did / wants to do, in plain words; True marks ones that reach outside the place.
STUDIO_WORDS = {
    "list_roblox_studios": ("Checked which Studio windows are open", "Check which Studio windows are open", False),
    "set_active_studio": ("Picked a Studio window to work in", "Pick a Studio window to work in", False),
    "get_studio_state": ("Checked Roblox Studio", "Check Roblox Studio", False),
    "script_read": ("Read a script in Roblox Studio", "Read a script in Roblox Studio", False),
    "script_search": ("Searched your scripts", "Search your scripts", False),
    "script_grep": ("Searched your scripts", "Search your scripts", False),
    "multi_edit": ("Edited scripts in Roblox Studio", "Change scripts in Roblox Studio", False),
    "search_game_tree": ("Looked through your place", "Look through your place", False),
    "inspect_instance": ("Looked at part of your place", "Look at part of your place", False),
    "execute_luau": ("Ran Luau code in Roblox Studio", "Run Luau code in Roblox Studio", False),
    "start_stop_play": ("Started or stopped a playtest", "Start or stop a playtest", False),
    "get_console_output": ("Read Studio's output", "Read Studio's output", False),
    "screen_capture": ("Looked at the Studio viewport", "Look at the Studio viewport", False),
    "character_navigation": ("Moved the playtest character", "Move the playtest character", False),
    "user_keyboard_input": ("Pressed keys in the playtest", "Press keys in the playtest", False),
    "user_mouse_input": ("Used the mouse in the playtest", "Use the mouse in the playtest", False),
    "search_asset": ("Searched the Creator Store", "Search the Creator Store", False),
    "insert_asset": ("Inserted an asset into your place", "Insert an asset into your place", False),
    "generate_mesh": ("Made a mesh with Roblox's AI", "Make a mesh with Roblox's AI", False),
    "generate_material": ("Made a material with Roblox's AI", "Make a material with Roblox's AI", False),
    "generate_animation": ("Made an animation with Roblox's AI", "Make an animation with Roblox's AI", False),
    "generate_avatar": ("Made an avatar with Roblox's AI", "Make an avatar with Roblox's AI", False),
    "generate_procedural_model": ("Built a model from parts", "Build a model from parts", False),
    "wait_job_finished": ("Waited for Roblox's AI", "Wait for Roblox's AI", False),
    "upload_image": ("Uploaded an image to Roblox", "Upload an image to your Roblox account", True),
    "store_image": ("Saved an image to Roblox", "Save an image to your Roblox account", True),
    "save_place": ("Saved your place", "Save your place", False),
    "subagent": ("Asked Studio's assistant for help", "Ask Studio's assistant for help", False),
    "skill": ("Read a Roblox guide", "Read a Roblox guide", False),
    "http_get": ("Read a Roblox web page", "Read a Roblox web page", False),
    "submit_feedback": ("Sent feedback to Roblox", "Send feedback to Roblox", True),
}
RISKY = re.compile(
    r"(^|[\s;&|(])(sudo|pkexec|rm|dd|mkfs\S*|shred|wipefs|chmod\s+-R|chown|systemctl|rpm-ostree|bootc|"
    r"flatpak\s+(uninstall|remove)|git\s+push\s+.*--force|kill(all)?)\b|>\s*/dev/|\|\s*(ba)?sh\b"
)


def data_home():
    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def find_claude():
    local = os.path.expanduser("~/.local/bin/claude")
    if os.access(local, os.X_OK):
        return local
    return shutil.which("claude")


def short(value, limit=140):
    value = " ".join(str(value or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def nice_path(path):
    path = str(path or "")
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


# --- files: attachments and previews ---------------------------------------------------------

# Pictures Claude can see directly (the API's image types). Bigger ones go by path; Claude Code's Read
# tool opens and shrinks them.
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
IMAGE_INLINE_LIMIT = 3_750_000  # about 5 MB once base64-encoded, the API's limit for one picture
UPLOAD_LIMIT = 50 * 1024 * 1024
PREVIEW_TEXT_LIMIT = 2_000_000
TOOL_IMAGE_LIMIT = 3_000_000  # pictures from tools (screenshots) shown in the chat, as base64 characters
TEXT_KINDS = {
    ".md": "markdown", ".markdown": "markdown",
    ".txt": "text", ".log": "text", ".csv": "text", ".tsv": "text", ".json": "text", ".yaml": "text",
    ".yml": "text", ".toml": "text", ".ini": "text", ".conf": "text", ".xml": "text", ".py": "text",
    ".js": "text", ".ts": "text", ".lua": "text", ".luau": "text", ".sh": "text", ".c": "text", ".h": "text",
    ".cpp": "text", ".cs": "text", ".java": "text", ".rs": "text", ".go": "text", ".css": "text", ".gd": "text",
}
ATTACHMENTS_OPEN = "<attachments>"
ATTACHMENTS_CLOSE = "</attachments>"


def human_size(size):
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def file_kind(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in IMAGE_TYPES:
        return "image"
    if ext == ".svg":
        return "svg"
    if ext in (".html", ".htm"):
        return "html"
    if ext == ".pdf":
        return "pdf"
    return TEXT_KINDS.get(ext, "file")


def file_info(path):
    """A file the person attached or Peanut shows: its path, name, size and kind, or None."""
    try:
        path = os.path.realpath(os.path.expanduser(str(path)))
        if not os.path.isfile(path):
            return None
        size = os.path.getsize(path)
    except (OSError, ValueError):
        return None
    return {"path": path, "name": os.path.basename(path), "size": size, "size_text": human_size(size),
            "kind": file_kind(path), "url": "file://" + urllib.parse.quote(path)}


def safe_name(name):
    name = os.path.basename(str(name or "")).strip().replace("\0", "")
    name = re.sub(r"[^\w.\- ()]+", "_", name).strip(". ") or "file"
    return name[:120]


def attachments_note(files):
    """The text block that tells Claude about attached files (and lets the history show them again)."""
    lines = [ATTACHMENTS_OPEN]
    for info in files:
        lines.append(f"- {info['path']} ({info['kind']}, {info['size_text']})")
    lines.append(ATTACHMENTS_CLOSE)
    lines.append("The person attached these files. Pictures small enough are included above; open the others "
                 "with the Read tool.")
    return "\n".join(lines)


def parse_attachments_note(text):
    """Attached files listed in a note made by attachments_note()."""
    if not text.lstrip().startswith(ATTACHMENTS_OPEN):
        return []
    files = []
    for line in text.split(ATTACHMENTS_CLOSE, 1)[0].splitlines()[1:]:
        match = re.match(r"- (/.+?) \((\w+), ([^)]*)\)$", line.strip())
        if match:
            path = match.group(1)
            files.append({"path": path, "name": os.path.basename(path), "kind": match.group(2),
                          "size_text": match.group(3), "url": "file://" + urllib.parse.quote(path)})
    return files


def tool_image(content):
    """The first picture in a tool result, as a data URL small enough to show, or ""."""
    if not isinstance(content, list):
        return ""
    for block in content:
        if not isinstance(block, dict) or block.get("type") != "image":
            continue
        source = block.get("source") if isinstance(block.get("source"), dict) else block
        data = source.get("data")
        mime = source.get("media_type") or source.get("mimeType") or "image/png"
        if isinstance(data, str) and data and len(data) <= TOOL_IMAGE_LIMIT and re.fullmatch(r"image/[\w.+-]+", mime):
            return f"data:{mime};base64,{data}"
    return ""


def result_text(content, limit=4000):
    if isinstance(content, str):
        out = content
    elif isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(block.get("text", ""))
                elif block.get("type") == "image":
                    parts.append("[picture]")
        out = "\n".join(parts)
    else:
        out = ""
    return out if len(out) <= limit else out[:limit] + "\n…"


def describe_tool(name, args):
    """What Peanut did, in plain words: (title, detail)."""
    args = args if isinstance(args, dict) else {}
    if name == "Bash":
        return short(args.get("description") or "Ran a command", 120), str(args.get("command", ""))
    if name == "Read":
        return f"Read {nice_path(args.get('file_path'))}", ""
    if name == "Write":
        return f"Wrote {nice_path(args.get('file_path'))}", short(args.get("content", ""), 800)
    if name in ("Edit", "MultiEdit", "NotebookEdit"):
        target = args.get("file_path") or args.get("notebook_path")
        old, new = args.get("old_string"), args.get("new_string")
        detail = f"- {short(old, 300)}\n+ {short(new, 300)}" if old is not None and new is not None else ""
        return f"Edited {nice_path(target)}", detail
    if name == "Glob":
        return f"Looked for {short(args.get('pattern'), 80)}", nice_path(args.get("path", ""))
    if name == "Grep":
        return f"Searched files for “{short(args.get('pattern'), 60)}”", nice_path(args.get("path", ""))
    if name == "WebSearch":
        return f"Searched the web for “{short(args.get('query'), 80)}”", ""
    if name == "WebFetch":
        return f"Read {short(args.get('url'), 90)}", ""
    if name in ("TodoWrite", "TaskCreate", "TaskUpdate", "TaskList"):
        return "Updated its to-do list", ""
    if name in ("Task", "Agent"):
        return f"Started a helper: {short(args.get('description') or args.get('prompt'), 80)}", ""
    if name == "ExitPlanMode":
        return "Peanut has a plan", str(args.get("plan", ""))
    if name.startswith(f"mcp__{STUDIO_SERVER}__"):
        tool = name.split("__", 2)[2]
        title = STUDIO_WORDS.get(tool, (f"Used {tool.replace('_', ' ')} in Roblox Studio",))[0]
        return title, studio_detail(tool, args)
    if name == "mcp__peanutos__computer":
        return computer_words(args, done=True), ""
    if name.startswith("mcp__peanutos__"):
        tool = name.split("__", 2)[2]
        if tool == "screenshot":
            return "Looked at your screen", ""
        if tool == "peanutos_status":
            return "Checked PeanutOS", ""
        if tool == "open_app":
            return f"Opened {short(args.get('target'), 80)}", ""
        if tool == "peanutos_update":
            return ("Checked for a PeanutOS update" if args.get("action") != "install" else "Downloaded the PeanutOS update"), ""
    if name.startswith("mcp__"):
        parts = name.split("__", 2)
        server, tool = (parts[1], parts[2]) if len(parts) == 3 else ("", name)
        return f"Used {tool.replace('_', ' ')}" + (f" ({server})" if server else ""), short(json.dumps(args), 800)
    return f"Used {name}", short(json.dumps(args), 800)


def describe_request(name, args):
    """What Peanut wants to do, for the approval card: (title, detail, risky)."""
    args = args if isinstance(args, dict) else {}
    if name == "Bash":
        command = str(args.get("command", ""))
        return short(args.get("description") or "Run a command", 120), command, bool(RISKY.search(command))
    if name == "Write":
        return f"Create or replace {nice_path(args.get('file_path'))}", short(args.get("content", ""), 800), False
    if name in ("Edit", "MultiEdit", "NotebookEdit"):
        return f"Change {nice_path(args.get('file_path') or args.get('notebook_path'))}", describe_tool(name, args)[1], False
    if name == "WebFetch":
        return "Open a web page", str(args.get("url", "")), False
    if name == "WebSearch":
        return "Search the web", str(args.get("query", "")), False
    if name == "ExitPlanMode":
        return "Peanut has a plan. Go ahead?", str(args.get("plan", "")), False
    if name == "mcp__peanutos__computer":
        typed = str(args.get("text") or "") if args.get("action") == "type" else ""
        return computer_words(args, done=False), typed, False
    if name == "mcp__peanutos__peanutos_update":
        if args.get("action") == "install":
            return "Download the new PeanutOS (asks for your password)", "", True
        return "Check for a PeanutOS update", "", False
    if name.startswith(f"mcp__{STUDIO_SERVER}__"):
        tool = name.split("__", 2)[2]
        _, ask, outside = STUDIO_WORDS.get(tool, (None, f"Use {tool.replace('_', ' ')} in Roblox Studio", False))
        return ask, studio_detail(tool, args), outside
    if name.startswith("mcp__"):
        parts = name.split("__", 2)
        tool = parts[2] if len(parts) == 3 else name
        return f"Use {tool.replace('_', ' ')} ({parts[1] if len(parts) == 3 else 'connector'})", short(json.dumps(args), 800), False
    return f"Use {name}", short(json.dumps(args), 800), False


def computer_words(args, done):
    """'Clicked at (512, 300)' / 'Click at (512, 300)', and so on."""
    action = str(args.get("action") or "")
    at = f"({args.get('x', '?')}, {args.get('y', '?')})"
    words = {
        "click": ("Clicked at", "Click at"), "double_click": ("Double-clicked at", "Double-click at"),
        "right_click": ("Right-clicked at", "Right-click at"), "middle_click": ("Middle-clicked at", "Middle-click at"),
        "move": ("Moved the pointer to", "Move the pointer to"),
    }
    if action in words:
        return f"{words[action][0 if done else 1]} {at} on the screen"
    if action == "drag":
        return f"{'Dragged' if done else 'Drag'} from {at} to ({args.get('to_x', '?')}, {args.get('to_y', '?')})"
    if action == "scroll":
        return f"{'Scrolled' if done else 'Scroll'} {args.get('direction') or 'down'} at {at}"
    if action == "type":
        return f"{'Typed' if done else 'Type'} “{short(args.get('text'), 60)}”"
    if action == "key":
        return f"{'Pressed' if done else 'Press'} {short(args.get('keys'), 40)}"
    return f"{'Used' if done else 'Use'} the mouse and keyboard"


def studio_detail(tool, args):
    """The part of a Studio tool call worth showing: the code, the edit, or the arguments."""
    for key in ("code", "source", "luau", "script"):
        if isinstance(args.get(key), str) and args[key].strip():
            return short(args[key], 1500) if tool != "execute_luau" else args[key][:4000]
    return short(json.dumps(args, ensure_ascii=False), 800) if args else ""


def studio_running():
    """Whether Roblox Studio is open. Under Wine its process is named after RobloxStudioBeta.exe
    (the program itself, not just a command that mentions it)."""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                program = f.read().split(b"\0", 1)[0].replace(b"\\", b"/").lower()
            with open(f"/proc/{pid}/comm", "rb") as f:
                name = f.read().strip().lower()
        except OSError:
            continue
        if program.endswith(b"/robloxstudiobeta.exe") or program == b"robloxstudiobeta.exe" or name == b"robloxstudiobet":
            return True
    return False


def studio_mcp_ready():
    """Studio's MCP server can be reached: the helper is there, Vinegar installed Studio, and it's open."""
    versions = os.path.expanduser(VINEGAR_VERSIONS)
    return (
        os.access(STUDIO_MCP, os.X_OK)
        and bool(glob.glob(os.path.join(versions, "version-*", "StudioMCP.exe")))
        and studio_running()
    )


def approval_key(name, args):
    """What "always allow in this chat" covers: a tool, or for commands the program being run."""
    if name == "Bash" and isinstance(args, dict):
        words = str(args.get("command", "")).split()
        return f"Bash:{words[0] if words else ''}"
    return name


def valid_model(model):
    return isinstance(model, str) and (
        any(choice["id"] == model for choice in MODEL_CHOICES) or bool(CUSTOM_MODEL.fullmatch(model))
    )


def model_info(model):
    """The MODEL_CHOICES entry for a model name, or a made-up one for a name you typed yourself."""
    for choice in MODEL_CHOICES:
        if choice["id"] == model:
            return choice
    low = str(model).lower()
    return {"id": model, "label": model, "group": "Your model", "efforts": EFFORTS, "auto": "",
            "credits": "fable" in low or "[1m]" in low, "custom": True}


def known_model(reported):
    """Which MODEL_CHOICES entry a model name Claude Code reports belongs to (it may add a date or [1m])."""
    base = str(reported or "").replace("[1m]", "")
    best = None
    for choice in MODEL_CHOICES:
        cid = choice["id"]
        if cid.startswith("claude-") and (base == cid or re.fullmatch(re.escape(cid) + r"-\d{8}", base)):
            if best is None or len(cid) > len(best["id"]):
                best = choice
    return best


def model_name(reported):
    choice = known_model(reported)
    return choice["label"] if choice else str(reported or "")


def plan_label(info):
    for key in ("subscriptionType", "subscription", "plan", "planName"):
        value = info.get(key)
        if isinstance(value, str) and value:
            return value.replace("_", " ").title() + " plan"
    method = info.get("authMethod", "")
    return {"claude.ai": "Claude account", "api_key": "API key", "oauth_token": "Claude account"}.get(method, "")


def transcript_path(session_id):
    if not re.fullmatch(r"[0-9A-Za-z_-]{8,80}", session_id or ""):
        return None
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    matches = glob.glob(os.path.join(base, "projects", "*", session_id + ".jsonl"))
    return max(matches, key=os.path.getmtime) if matches else None


def load_transcript(session_id, limit=400):
    path = transcript_path(session_id)
    items, tools = [], {}
    if not path:
        return items
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if not isinstance(entry, dict) or entry.get("isSidechain") or entry.get("isMeta"):
                continue
            kind = entry.get("type")
            content = (entry.get("message") or {}).get("content")
            if kind == "user":
                if isinstance(content, str):
                    if content.strip() and not content.lstrip().startswith("<"):
                        items.append({"kind": "user", "text": content})
                    continue
                if not isinstance(content, list):
                    continue
                texts = [
                    b.get("text", "") for b in content
                    if isinstance(b, dict) and b.get("type") == "text" and not b.get("text", "").lstrip().startswith("<")
                ]
                files = [
                    f for b in content if isinstance(b, dict) and b.get("type") == "text"
                    for f in parse_attachments_note(b.get("text", ""))
                ]
                if any(t.strip() for t in texts) or files:
                    items.append({"kind": "user", "text": "\n".join(texts), "files": files})
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in tools:
                        card = tools[b["tool_use_id"]]
                        card["ok"] = not b.get("is_error")
                        card["output"] = result_text(b.get("content"), 2000)
                        card["image"] = tool_image(b.get("content"))
            elif kind == "assistant" and isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "text" and b.get("text", "").strip():
                        if items and items[-1]["kind"] == "assistant":
                            items[-1]["text"] += "\n\n" + b["text"]
                        else:
                            items.append({"kind": "assistant", "text": b["text"]})
                    elif b.get("type") == "tool_use":
                        title, detail = describe_tool(b.get("name", ""), b.get("input"))
                        card = {"kind": "tool", "id": b.get("id"), "title": title, "detail": detail, "ok": True, "output": ""}
                        tools[b.get("id")] = card
                        items.append(card)
    return items[-limit:]


class Peanut:
    def __init__(self, emit):
        self.emit = emit
        self.dir = os.path.join(data_home(), "peanut")
        self.workspace = os.path.join(self.dir, "workspace")
        os.makedirs(self.workspace, exist_ok=True)
        self.settings_path = os.path.join(self.dir, "settings.json")
        self.index_path = os.path.join(self.dir, "conversations.json")
        self.settings = {"mode": "ask", "model": "default", "effort": "", "default_is": ""}
        saved = self._load(self.settings_path, {})
        self.settings.update(saved if isinstance(saved, dict) else {})
        if self.settings.get("mode") not in MODES:
            self.settings["mode"] = "ask"
        model = self.settings.get("model")
        model = OLD_MODELS.get(model, model) if isinstance(model, str) else "default"
        self.settings["model"] = model if valid_model(model) else "default"
        if self.settings.get("effort") not in ("",) + EFFORTS:
            self.settings["effort"] = ""
        self.conversations = [c for c in self._load(self.index_path, []) if isinstance(c, dict) and c.get("id")]
        self.current = None
        self.proc = None
        self.turn = None
        self.lock = threading.RLock()
        self.pending = {}
        self.always = {}
        self.previews = set()
        self.remote = {}
        self.computer = None
        self.studio_connected = False
        self.inbox = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()
        self._start_socket()

    # --- storage ---------------------------------------------------------------------------

    @staticmethod
    def _load(path, default):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    @staticmethod
    def _save(path, value):
        tmp = f"{path}.{os.getpid()}-{threading.get_ident()}.tmp"  # two threads may save at once
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(value, f, indent=1)
        os.replace(tmp, path)

    def _remember(self, session_id, first_text, replaced=None):
        with self.lock:
            entry = next((c for c in self.conversations if c["id"] in (session_id, replaced)), None)
            if entry is None:
                entry = {"id": session_id, "title": short(first_text, 60) or "New chat"}
                self.conversations.insert(0, entry)
            entry["id"] = session_id
            entry["updated"] = time.time()
            self.conversations.sort(key=lambda c: c.get("updated", 0), reverse=True)
            self.conversations = self.conversations[:200]
            self._save(self.index_path, self.conversations)

    # --- messages from the window ------------------------------------------------------------

    def handle(self, msg):
        if not isinstance(msg, dict):
            return
        if msg.get("type") == "approval_reply":
            self._approval_reply(msg)
        elif msg.get("type") == "stop":
            self.stop()
        else:
            self.inbox.put(msg)

    def _worker(self):
        while True:
            msg = self.inbox.get()
            try:
                self._dispatch(msg)
            except Exception as exc:
                self.emit({"type": "notice", "level": "error", "text": f"Peanut hit a problem: {exc}"})

    def _dispatch(self, msg):
        kind = msg.get("type")
        if kind == "hello":
            self.emit(self.state_event())
        elif kind == "send":
            files = msg.get("attachments") if isinstance(msg.get("attachments"), list) else []
            self.send(str(msg.get("text", "")), msg.get("mode"), [str(p) for p in files][:20])
        elif kind == "attach_paths":
            self.attach_paths(msg.get("paths") if isinstance(msg.get("paths"), list) else [])
        elif kind == "upload":
            self.upload(msg.get("name"), msg.get("data"))
        elif kind == "open_file":
            self.open_file(str(msg.get("path", "")))
        elif kind == "preview_file":
            self.show_file(str(msg.get("path", "")), str(msg.get("title", "")))
        elif kind == "continue_elsewhere":
            self.continue_elsewhere()
        elif kind == "new_chat":
            if self._idle():
                self.current = None
                self.emit({"type": "history", "id": None, "title": "New chat", "items": []})
        elif kind == "open_chat":
            self.open_chat(str(msg.get("id", "")))
        elif kind == "delete_chat":
            self.delete_chat(str(msg.get("id", "")))
        elif kind == "set_mode" and msg.get("mode") in MODES:
            self.settings["mode"] = msg["mode"]
            self._save(self.settings_path, self.settings)
        elif kind == "set_model":
            self.set_model(msg.get("model"), msg.get("confirm_credits") is True)
        elif kind == "set_effort" and msg.get("effort", "") in ("",) + EFFORTS:
            self.settings["effort"] = msg.get("effort", "")
            self._save(self.settings_path, self.settings)
            self.emit({"type": "settings", "settings": self.public_settings()})
        elif kind == "setup":
            self.setup_action(str(msg.get("action", "")))
        elif kind == "open_link":
            url = str(msg.get("url", ""))
            if re.match(r"^https?://", url):
                subprocess.Popen(["xdg-open", url], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # --- attachments and previews -------------------------------------------------------------

    def attach_paths(self, paths):
        """Files the person picked or dropped (by path): tell the window what they are."""
        files, missing = [], []
        for path in paths[:20]:
            info = file_info(path)
            (files if info else missing).append(info or str(path))
        if files:
            self.emit({"type": "attached", "files": files})
        if missing:
            self.emit({"type": "notice", "level": "warn", "text": f"Couldn't attach {short(', '.join(missing), 200)}: not a file Peanut can open."})

    def upload(self, name, data):
        """A file dropped or pasted into the window as its contents: save it, then attach it."""
        try:
            raw = base64.b64decode(str(data or ""), validate=True)
        except (ValueError, TypeError):
            self.emit({"type": "notice", "level": "error", "text": "Couldn't read that file."})
            return
        if len(raw) > UPLOAD_LIMIT:
            self.emit({"type": "notice", "level": "error", "text": f"That file is over {human_size(UPLOAD_LIMIT)}. Attach it from its folder instead (the paperclip)."})
            return
        folder = os.path.join(self.dir, "attachments", time.strftime("%Y-%m-%d"))
        os.makedirs(folder, exist_ok=True)
        base, ext = os.path.splitext(safe_name(name))
        path = os.path.join(folder, base + ext)
        counter = 1
        while os.path.exists(path):
            counter += 1
            path = os.path.join(folder, f"{base} ({counter}){ext}")
        with open(path, "wb") as f:
            f.write(raw)
        self.attach_paths([path])

    def user_content(self, text, files):
        """The message for Claude: pictures it can see directly, the text, and a list of attached files."""
        content = []
        for info in files:
            mime = IMAGE_TYPES.get(os.path.splitext(info["path"])[1].lower())
            if mime and info["size"] <= IMAGE_INLINE_LIMIT:
                try:
                    with open(info["path"], "rb") as f:
                        data = base64.b64encode(f.read()).decode()
                except OSError:
                    continue
                content.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}})
        if text:
            content.append({"type": "text", "text": text})
        if files:
            content.append({"type": "text", "text": attachments_note(files)})
        return content

    def open_file(self, path):
        info = file_info(path)
        if info:
            subprocess.Popen(["xdg-open", info["path"]], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def show_file(self, path, title="", from_tool=False):
        """Show a file in the window: pictures in the chat, pages and documents in the preview panel.
        Returns a sentence for Claude about what happened."""
        info = file_info(path)
        if not info:
            return f"There's no file at {path}."
        event = {"type": "preview", "title": title or info["name"], "from_tool": from_tool, **info}
        if info["kind"] in ("markdown", "text"):
            if info["size"] > PREVIEW_TEXT_LIMIT:
                self.open_file(info["path"])
                return f"{info['name']} is too big to preview, so it opened in its app instead."
            with open(info["path"], encoding="utf-8", errors="replace") as f:
                event["text"] = f.read()
        elif info["kind"] in ("pdf", "file"):
            self.open_file(info["path"])
            return f"Opened {info['name']} in its app (Peanut can't preview this kind of file)."
        with self.lock:
            self.previews.add(info["url"])
        self.emit(event)
        where = "in the chat" if info["kind"] == "image" else "in a preview next to the chat"
        return f"Showed {info['name']} to the person {where}."

    # --- mouse and keyboard (see peanut_computer.py) -------------------------------------------

    def computer_action(self, request):
        """One mouse or keyboard action from the computer tool, already approved by Claude Code."""
        with self.lock:
            turn = self.turn
        if turn is not None and (turn["stopped"] or turn["mode"] == "look"):
            return {"ok": False, "text": "Peanut isn't allowed to use the mouse and keyboard right now."}
        if self.computer is None:
            import peanut_computer
            self.computer = peanut_computer.Computer(self._rd_token, self._save_rd_token)
        try:
            return {"ok": True, "text": self.computer.do(request)}
        except Exception as exc:  # ComputerError carries a sentence for Claude; anything else too
            return {"ok": False, "text": str(exc) or "The mouse and keyboard didn't respond."}

    def public_settings(self):
        """Settings the window may see (not KDE's remote control token)."""
        return {k: v for k, v in self.settings.items() if k != "remote_desktop_token"}

    def _rd_token(self):
        return str(self.settings.get("remote_desktop_token") or "")

    def _save_rd_token(self, token):
        self.settings["remote_desktop_token"] = token
        self._save(self.settings_path, self.settings)

    def preview_allowed(self, url):
        """Whether the window may load this file in its preview panel (the page asks for these)."""
        with self.lock:
            return str(url).split("#", 1)[0] in self.previews

    def set_model(self, model, confirmed_credits=False):
        model = str(model or "").strip()
        if not valid_model(model):
            self.emit({"type": "notice", "level": "error",
                       "text": f"“{short(model, 60)}” isn't a model name Peanut can use. Model names look like claude-opus-5-5."})
        elif model_info(model).get("credits") and not confirmed_credits:
            pass  # the window asks first; without a yes, keep the old model
        else:
            self.settings["model"] = model
            self._save(self.settings_path, self.settings)
        self.emit({"type": "settings", "settings": self.public_settings()})

    def _idle(self):
        if self.proc:
            self.emit({"type": "notice", "level": "info", "text": "Peanut is still working. Stop it first, or wait a moment."})
            return False
        return True

    # --- setup ---------------------------------------------------------------------------------

    def setup_state(self):
        claude = find_claude()
        state = {"installed": bool(claude), "signed_in": False, "plan": "", "email": "", "claude_app": False}
        app_dir = os.path.join(data_home(), "peanutos", "claude-app", "current")
        state["claude_app"] = os.path.exists(app_dir)
        state["claude_app_available"] = os.path.exists(CLAUDE_APP_TOOL)
        if claude:
            try:
                proc = subprocess.run([claude, "auth", "status"], capture_output=True, text=True, timeout=30)
                info = {}
                if proc.stdout.strip().startswith("{"):
                    info = json.loads(proc.stdout)
                state["signed_in"] = proc.returncode == 0 and info.get("authMethod", "x") != "none"
                state["plan"] = plan_label(info)
                state["email"] = str(info.get("email") or info.get("emailAddress") or "")
            except (OSError, subprocess.TimeoutExpired, ValueError):
                pass
        return state

    def state_event(self):
        with self.lock:
            conversations = list(self.conversations)
        return {
            "type": "state",
            "setup": self.setup_state(),
            "settings": self.public_settings(),
            "models": [dict(choice, efforts=list(choice["efforts"])) for choice in MODEL_CHOICES],
            "conversations": conversations,
            "current": self.current,
            "running": bool(self.proc),
        }

    # --- continue on the phone or the web (Claude Code's Remote Control) ------------------------

    def remote_open(self, session):
        """Whether this chat is open in a Remote Control window right now."""
        proc = self.remote.get(session) if session else None
        if proc is None:
            return False
        if proc.poll() is None:
            return True
        self.remote.pop(session, None)
        return False

    def remote_args(self, claude, session, name, mode):
        studio = studio_mcp_ready()
        model = self.settings.get("model") or "default"
        args = [
            claude, "--resume", session, "--remote-control", name,
            "--permission-mode", MODES[mode],
            "--mcp-config", json.dumps(self.mcp_config(studio)),
            "--allowedTools", self.allowed_tools(studio),
            "--add-dir", os.path.expanduser("~"),
            "--model", model,
        ]
        if os.path.exists(SYSTEM_PROMPT):
            args += ["--append-system-prompt-file", SYSTEM_PROMPT]
        if self.effort_for(model):
            args += ["--effort", self.effort_for(model)]
        return args

    def continue_elsewhere(self):
        """Open the current chat in Claude Code with Remote Control on, in a terminal window, so the
        person can carry on from the Claude app on their phone or claude.ai/code (and share it there)."""
        if not self._idle():
            return
        session = self.current
        if not session:
            self.emit({"type": "notice", "level": "info", "text": "Send Peanut a message first, then you can continue the chat on your phone."})
            return
        if self.remote_open(session):
            self.emit({"type": "notice", "level": "info", "text": "This chat is already open for your phone (the Remote Control window)."})
            return
        claude = find_claude()
        if not claude or not shutil.which("konsole"):
            self.emit({"type": "notice", "level": "error", "text": "Couldn't open Remote Control: Claude Code or the terminal app is missing."})
            return
        title = next((c.get("title", "") for c in self.conversations if c["id"] == session), "") or "chat"
        name = short(f"Peanut: {title}", 60)
        cmd = ["konsole", "--separate", "--hide-menubar", "--workdir", self.workspace, "-e",
               *self.remote_args(claude, session, name, self.settings["mode"])]
        try:
            proc = subprocess.Popen(cmd, cwd=self.workspace, env=self.claude_env(), start_new_session=True,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            self.emit({"type": "notice", "level": "error", "text": f"Couldn't open Remote Control: {exc}"})
            return
        self.remote[session] = proc
        threading.Thread(target=self._watch_remote, args=(session, proc), daemon=True).start()
        self.emit({"type": "remote", "session": session, "open": True, "name": name})

    def _watch_remote(self, session, proc):
        proc.wait()
        with self.lock:
            if self.remote.get(session) is proc:
                self.remote.pop(session, None)
        self.emit({"type": "remote", "session": session, "open": False})
        if self.current == session and not self.proc:
            self.open_chat(session)  # show what happened while it was on the phone

    def run_in_terminal(self, script):
        if shutil.which("konsole"):
            cmd = ["konsole", "--hide-menubar", "-e", "bash", "-lc", script]
        elif shutil.which("xdg-terminal-exec"):
            cmd = ["xdg-terminal-exec", "bash", "-lc", script]
        else:
            self.emit({"type": "notice", "level": "error", "text": "Couldn't find a terminal app to run the setup in."})
            return
        subprocess.Popen(cmd, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def setup_action(self, action):
        done = 'echo; echo "All done. You can close this window and go back to Peanut."; read -r -p "Press Enter to close. " _'
        if action == "install_claude_code":
            self.run_in_terminal(
                'echo "Installing Claude Code, Anthropic\'s official agent (it keeps itself updated)…"; echo; '
                f"curl -fsSL {CLAUDE_INSTALL_URL} | bash; {done}"
            )
        elif action == "sign_in":
            claude = find_claude() or "claude"
            self.run_in_terminal(
                'echo "Sign in with your Claude account. A browser window opens; come back here when it says you are signed in."; echo; '
                f"'{claude}' auth login; {done}"
            )
        elif action == "install_claude_app":
            self.run_in_terminal(f"{CLAUDE_APP_TOOL} install; {done}")
        elif action == "open_claude_app":
            subprocess.Popen([CLAUDE_APP_TOOL, "open"], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.emit(self.state_event())

    # --- chats ------------------------------------------------------------------------------------

    def open_chat(self, conv_id):
        if not self._idle():
            return
        entry = next((c for c in self.conversations if c["id"] == conv_id), None)
        if not entry:
            return
        self.current = conv_id
        self.emit({"type": "history", "id": conv_id, "title": entry.get("title", ""), "items": load_transcript(conv_id),
                   "remote": self.remote_open(conv_id)})

    def delete_chat(self, conv_id):
        if not self._idle():
            return
        with self.lock:
            self.conversations = [c for c in self.conversations if c["id"] != conv_id]
            self._save(self.index_path, self.conversations)
        path = transcript_path(conv_id)
        if path:
            try:
                os.remove(path)
            except OSError:
                pass
        if self.current == conv_id:
            self.current = None
            self.emit({"type": "history", "id": None, "title": "New chat", "items": []})
        self.emit({"type": "conversations", "conversations": list(self.conversations), "current": self.current})

    # --- running a turn ------------------------------------------------------------------------------

    def mcp_config(self, studio=False):
        mcp = {
            "mcpServers": {
                "peanutos": {
                    "type": "stdio",
                    "command": sys.executable or "/usr/bin/python3",
                    "args": [MCP_SERVER],
                    "env": {"PEANUT_SOCKET": self.socket_path},
                }
            }
        }
        if studio:
            mcp["mcpServers"][STUDIO_SERVER] = {"type": "stdio", "command": STUDIO_MCP, "args": []}
        return mcp

    @staticmethod
    def allowed_tools(studio=False):
        allowed = PRE_ALLOWED
        if studio:
            allowed += "," + ",".join(f"mcp__{STUDIO_SERVER}__{tool}" for tool in STUDIO_LOOK_TOOLS)
        return allowed

    def claude_args(self, claude, mode, session, studio=False):
        mcp = self.mcp_config(studio)
        allowed = self.allowed_tools(studio)
        args = [
            claude, "-p",
            "--output-format", "stream-json", "--verbose", "--include-partial-messages",
            "--input-format", "stream-json",
            "--permission-mode", MODES[mode],
            "--permission-prompt-tool", "mcp__peanutos__approve",
            "--mcp-config", json.dumps(mcp),
            "--allowedTools", allowed,
            "--add-dir", os.path.expanduser("~"),
        ]
        if os.path.exists(SYSTEM_PROMPT):
            args += ["--append-system-prompt-file", SYSTEM_PROMPT]
        # Always name the model: a resumed chat otherwise keeps the model it was saved with, and
        # "default" switches it back to your account's default.
        model = self.settings.get("model") or "default"
        args += ["--model", model]
        if self.effort_for(model):
            args += ["--effort", self.effort_for(model)]
        if session:
            args += ["--resume", session]
        return args

    def effort_for(self, model):
        """The effort level to ask for, or "" to leave it to Claude Code (or the model takes none)."""
        effort = self.settings.get("effort") or ""
        return effort if effort in EFFORTS and model_info(model)["efforts"] else ""

    def claude_env(self):
        env = dict(os.environ)
        local_bin = os.path.expanduser("~/.local/bin")
        if local_bin not in env.get("PATH", "").split(":"):
            env["PATH"] = local_bin + ":" + env.get("PATH", "/usr/bin:/bin")
        env["MCP_TOOL_TIMEOUT"] = "3600000"  # approvals and updates can take a while
        env.setdefault("MCP_TIMEOUT", "30000")
        if self.effort_for(self.settings.get("model") or "default"):
            env.pop("CLAUDE_CODE_EFFORT_LEVEL", None)  # it would win over the level picked in Peanut
        return env

    def send(self, text, mode=None, attachments=()):
        text = text.strip()
        files = [info for info in (file_info(p) for p in attachments) if info]
        if not text and not files:
            return
        if self.remote_open(self.current):
            self.emit({"type": "turn_end", "turn": None, "ok": False,
                       "error": "This chat is open on your phone or the web right now (the Remote Control window). "
                                "Close that window first, or start a new chat here."})
            return
        with self.lock:
            if self.proc:
                self.emit({"type": "notice", "level": "info", "text": "Peanut is still working on your last message."})
                return
            claude = find_claude()
            if not claude:
                self.emit(self.state_event())
                return
            if mode in MODES and mode != self.settings["mode"]:
                self.settings["mode"] = mode
                self._save(self.settings_path, self.settings)
            mode = self.settings["mode"]
            turn = {
                "id": uuid.uuid4().hex, "mode": mode, "model": self.settings.get("model") or "default",
                "text": text or ", ".join(info["name"] for info in files),
                "session": self.current, "started_session": self.current,
                "conv_key": self.current or "new-" + uuid.uuid4().hex,
                "counter": 0, "streamed": False, "msgs": {}, "cur_msg": None, "stderr": [], "result": None, "stopped": False,
                "studio": studio_mcp_ready(),
            }
            try:
                proc = subprocess.Popen(
                    self.claude_args(claude, mode, self.current, studio=turn["studio"]), cwd=self.workspace, env=self.claude_env(),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                )
            except OSError as exc:
                self.emit({"type": "turn_end", "turn": turn["id"], "ok": False, "error": f"Couldn't start Claude Code: {exc}"})
                return
            self.proc, self.turn = proc, turn
        message = {"type": "user", "message": {"role": "user", "content": self.user_content(text, files)}}
        try:
            proc.stdin.write((json.dumps(message) + "\n").encode())
            proc.stdin.close()
        except OSError:
            pass
        self.emit({"type": "turn_start", "turn": turn["id"], "mode": mode})
        threading.Thread(target=self._read_stderr, args=(proc, turn), daemon=True).start()
        threading.Thread(target=self._read_stdout, args=(proc, turn), daemon=True).start()

    def _read_stderr(self, proc, turn):
        for raw in proc.stderr:
            line = raw.decode(errors="replace").rstrip()
            if line:
                turn["stderr"] = (turn["stderr"] + [line])[-30:]

    def _read_stdout(self, proc, turn):
        for raw in proc.stdout:
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict):
                try:
                    self._on_message(msg, turn)
                except Exception as exc:
                    self.emit({"type": "notice", "level": "error", "text": f"Couldn't read part of Claude's answer: {exc}"})
        code = proc.wait()
        self._finish(turn, code)

    def _adopt_session(self, turn, session_id):
        if not session_id or turn["session"] == session_id:
            return
        with self.lock:
            turn["session"] = session_id
            if self.turn is turn:
                self.current = session_id
            if turn["conv_key"] in self.always:
                self.always[session_id] = self.always.pop(turn["conv_key"])
            turn["conv_key"] = session_id

    def _on_message(self, msg, turn):
        kind = msg.get("type")
        tid = turn["id"]
        if kind == "system":
            sub = msg.get("subtype")
            if sub == "init":
                self._adopt_session(turn, msg.get("session_id"))
                self._note_model(turn, str(msg.get("model") or ""))
                self._note_studio(turn, msg.get("mcp_servers"))
            elif sub == "api_retry":
                reason = {
                    "rate_limit": "You're near a usage limit, or Claude is busy",
                    "overloaded": "Claude is very busy right now",
                    "authentication_failed": "Peanut couldn't sign in to your Claude account",
                }.get(msg.get("error"), "Claude didn't answer")
                wait = round((msg.get("retry_delay_ms") or 0) / 1000)
                self.emit({"type": "notice", "level": "warn", "text": f"{reason}. Trying again in {wait} s…"})
            return
        if kind == "stream_event":
            if msg.get("parent_tool_use_id"):
                return
            event = msg.get("event") or {}
            etype = event.get("type")
            if etype == "message_start":
                turn["counter"] += 1
                turn["streamed"] = True
                # Remember which segment numbers this API message's text blocks streamed under, so the
                # final "assistant" messages (Claude Code sends one per content block, each with the
                # block at index 0) can be matched to them instead of drawn a second time.
                mid = (event.get("message") or {}).get("id")
                turn["cur_msg"] = mid
                if mid:
                    turn["msgs"][mid] = {"counter": turn["counter"], "texts": [], "used": 0}
            elif etype == "content_block_start":
                block = event.get("content_block") or {}
                if block.get("type") == "text":
                    info = turn["msgs"].get(turn["cur_msg"])
                    if info is not None:
                        info["texts"].append(event.get("index", 0))
                    self.emit({"type": "text_start", "turn": tid, "seg": f"{turn['counter']}:{event.get('index', 0)}"})
                elif block.get("type") == "tool_use":
                    self.emit({"type": "tool_start", "turn": tid, "id": block.get("id"), "title": "Working…", "detail": "", "pending": True})
                elif block.get("type") == "thinking":
                    self.emit({"type": "thinking", "turn": tid})
            elif etype == "content_block_delta":
                delta = event.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    self.emit({"type": "text_delta", "turn": tid, "seg": f"{turn['counter']}:{event.get('index', 0)}", "text": delta["text"]})
            return
        if kind == "assistant":
            parent = msg.get("parent_tool_use_id")
            mid = (msg.get("message") or {}).get("id")
            info = turn["msgs"].get(mid) if mid and not parent else None
            if not parent and info is None:
                if not turn["streamed"]:
                    turn["counter"] += 1
                if mid:
                    # Not streamed: later parts of the same message reuse this number.
                    info = turn["msgs"][mid] = {"counter": turn["counter"], "texts": [], "used": 0}
            content = (msg.get("message") or {}).get("content") or []
            for index, block in enumerate(content):
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and not parent:
                    if info is not None and info["used"] < len(info["texts"]):
                        seg = f"{info['counter']}:{info['texts'][info['used']]}"
                    elif info is not None:
                        seg = f"{info['counter']}:final{info['used']}"
                    else:
                        seg = f"{turn['counter']}:{index}"
                    if info is not None:
                        info["used"] += 1
                    self.emit({"type": "text_final", "turn": tid, "seg": seg, "text": block.get("text", "")})
                elif block.get("type") == "tool_use":
                    title, detail = describe_tool(block.get("name", ""), block.get("input"))
                    self.emit({"type": "tool_start", "turn": tid, "id": block.get("id"), "title": title, "detail": detail, "sub": bool(parent)})
            if not parent:
                turn["streamed"] = False
            return
        if kind == "user":
            content = (msg.get("message") or {}).get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        self.emit({
                            "type": "tool_end", "turn": tid, "id": block.get("tool_use_id"),
                            "ok": not block.get("is_error"), "output": result_text(block.get("content")),
                            "image": tool_image(block.get("content")),
                        })
            return
        if kind == "result":
            turn["result"] = msg
            self._adopt_session(turn, msg.get("session_id"))

    def _note_studio(self, turn, servers):
        """Say when Peanut connects to Roblox Studio, or couldn't."""
        if not turn.get("studio"):
            self.studio_connected = False
            return
        status = next((str(s.get("status", "")) for s in servers or [] if isinstance(s, dict) and s.get("name") == STUDIO_SERVER), "")
        if status == "connected":
            if not self.studio_connected:
                self.emit({"type": "notice", "level": "info", "text": "Peanut is connected to Roblox Studio."})
            self.studio_connected = True
        else:
            self.studio_connected = False
            self.emit({"type": "notice", "level": "warn",
                       "text": "Roblox Studio is open, but Peanut couldn't connect to it, so it can't work inside "
                               "Studio this time. In Studio, open the Assistant, then … > Manage MCP Servers, and "
                               "turn on Enable Studio as MCP server."})

    def _note_model(self, turn, used):
        """Tell the window which model is answering, and say so if it isn't the one picked."""
        if not used:
            return
        self.emit({"type": "model", "turn": turn["id"], "model": used, "label": model_name(used)})
        requested = turn["model"]
        if requested == "default":
            if self.settings.get("default_is") != model_name(used):
                self.settings["default_is"] = model_name(used)
                self._save(self.settings_path, self.settings)
                self.emit({"type": "settings", "settings": self.public_settings()})
            return
        picked = model_info(requested)
        if not picked.get("custom") and requested.startswith("claude-"):
            got = known_model(used)
            if got is not None and got["id"] != requested:
                self.emit({"type": "notice", "level": "warn",
                           "text": f"{got['label']} is answering instead of {picked['label']}. "
                                   f"{picked['label']} may not be available on your plan right now."})

    def _finish(self, turn, code):
        result = turn.get("result") or {}
        ok = code == 0 and not result.get("is_error") and result.get("subtype", "success") == "success"
        error = None
        if turn["stopped"]:
            ok, error = False, "Stopped."
        elif not ok:
            text = result.get("result") if isinstance(result.get("result"), str) else ""
            error = text or "\n".join(turn["stderr"][-4:]) or f"Claude Code stopped unexpectedly (exit {code})."
            low = error.lower()
            if "/login" in low or "not logged in" in low or "authenticat" in low or "invalid api key" in low:
                error = "Peanut isn't signed in to your Claude account. Open Setup and sign in."
            elif "model" in low and any(w in low for w in ("not found", "not available", "invalid", "does not exist", "not supported", "restricted")):
                error = (f"Claude Code couldn't use {model_info(turn['model'])['label']}: {short(error, 200)} "
                         "Pick another model under the message box.")
        if turn["session"]:
            self._remember(turn["session"], turn["text"], replaced=turn["started_session"])
        with self.lock:
            if self.turn is turn:
                self.proc, self.turn = None, None
        self._release_approvals()
        self.emit({"type": "turn_end", "turn": turn["id"], "ok": ok, "error": error, "session": turn["session"]})
        with self.lock:
            conversations = list(self.conversations)
        self.emit({"type": "conversations", "conversations": conversations, "current": self.current})

    def stop(self):
        with self.lock:
            proc, turn = self.proc, self.turn
        if not proc:
            return
        turn["stopped"] = True
        self._release_approvals()
        try:
            proc.send_signal(signal.SIGINT)
        except ProcessLookupError:
            return
        threading.Thread(target=self._reap, args=(proc,), daemon=True).start()

    @staticmethod
    def _reap(proc):
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()

    def shutdown(self):
        self.stop()
        if self.computer is not None:
            self.computer.close()
        try:
            self.server.close()
            os.unlink(self.socket_path)
        except OSError:
            pass

    # --- approvals ---------------------------------------------------------------------------------

    def _start_socket(self):
        runtime = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
        folder = os.path.join(runtime, "peanut")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        self.socket_path = os.path.join(folder, f"approve-{os.getpid()}-{uuid.uuid4().hex[:8]}.sock")
        try:
            os.unlink(self.socket_path)
        except FileNotFoundError:
            pass
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old_umask = os.umask(0o177)
        try:
            self.server.bind(self.socket_path)
        finally:
            os.umask(old_umask)
        self.server.listen(16)
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def _accept_loop(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve_approval, args=(conn,), daemon=True).start()

    def _serve_approval(self, conn):
        with conn:
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = conn.recv(65536)
                if not chunk or len(buf) > 8_000_000:
                    return
                buf += chunk
            try:
                request = json.loads(buf.decode())
            except ValueError:
                return
            request = request if isinstance(request, dict) else {}
            if request.get("type") == "show":
                answer = {"text": self.show_file(str(request.get("path", "")), str(request.get("title", "")), from_tool=True)}
            elif request.get("type") == "computer":
                answer = self.computer_action(request)
            else:
                answer = self.decide(request)
            try:
                conn.sendall((json.dumps(answer) + "\n").encode())
            except OSError:
                pass

    def decide(self, request):
        name = str(request.get("tool_name", ""))
        args = request.get("input") if isinstance(request.get("input"), dict) else {}
        with self.lock:
            turn = self.turn
        if turn is None or turn["stopped"]:
            return {"behavior": "deny", "message": "The user stopped this."}
        title, detail, risky = describe_request(name, args)
        if turn["mode"] == "look" and name != "ExitPlanMode":
            self.emit({"type": "notice", "level": "info", "text": f"Look mode kept Peanut from doing this: {title}"})
            return {
                "behavior": "deny",
                "message": "Peanut is in Look mode: you can look and explain, but not change anything. "
                "Tell the user what you would do. They can switch to Ask or Auto mode to let you do it.",
            }
        key = approval_key(name, args)
        if key in self.always.get(turn["conv_key"], set()):
            return {"behavior": "allow"}
        approval_id = uuid.uuid4().hex
        waiter = {"event": threading.Event(), "answer": None, "key": key, "conv": turn["conv_key"], "plan": name == "ExitPlanMode"}
        with self.lock:
            self.pending[approval_id] = waiter
        self.emit({
            "type": "approval", "turn": turn["id"], "id": approval_id, "title": title, "detail": detail,
            "risky": risky, "plan": name == "ExitPlanMode", "always": name != "ExitPlanMode",
        })
        waiter["event"].wait()
        with self.lock:
            self.pending.pop(approval_id, None)
        return waiter["answer"] or {"behavior": "deny", "message": "The user stopped this."}

    def _approval_reply(self, msg):
        with self.lock:
            waiter = self.pending.get(msg.get("id"))
        if not waiter or waiter["event"].is_set():
            return
        allow = bool(msg.get("allow"))
        if allow and msg.get("always"):
            self.always.setdefault(waiter["conv"], set()).add(waiter["key"])
        if allow and waiter.get("plan"):
            # "Go ahead" on a plan: Peanut leaves Look mode and asks before each change from here on.
            with self.lock:
                if self.turn is not None and self.turn["mode"] == "look":
                    self.turn["mode"] = "ask"
            if self.settings.get("mode") == "look":
                self.settings["mode"] = "ask"
                self._save(self.settings_path, self.settings)
                self.emit({"type": "mode", "mode": "ask"})
        waiter["answer"] = {"behavior": "allow"} if allow else {
            "behavior": "deny",
            "message": "The user chose not to allow this. Ask them what they'd like to do instead.",
        }
        waiter["event"].set()
        self.emit({"type": "approval_done", "id": msg.get("id"), "allowed": allow})

    def _release_approvals(self):
        with self.lock:
            waiting = list(self.pending.items())
        for approval_id, waiter in waiting:
            if not waiter["event"].is_set():
                waiter["answer"] = {"behavior": "deny", "message": "The user stopped this."}
                waiter["event"].set()
                self.emit({"type": "approval_done", "id": approval_id, "allowed": False})
