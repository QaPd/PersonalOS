#!/usr/bin/env python3
"""A stand-in for the `claude` CLI, for testing Peanut without an account.

Supports `claude auth status` and `claude -p` with stream-json input/output. For a prompt it streams a
short answer, asks permission for one Bash command through the --permission-prompt-tool (by starting
the MCP server from --mcp-config, like Claude Code does), "runs" it, then answers again. It also writes
a transcript under ~/.claude/projects/ so Peanut can reopen the chat.
"""

import json
import os
import subprocess
import sys
import time
import uuid


def out(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def arg(name, default=None):
    if name in sys.argv:
        i = sys.argv.index(name)
        return sys.argv[i + 1] if i + 1 < len(sys.argv) else default
    return default


class Mcp:
    def __init__(self, config):
        server = json.loads(config)["mcpServers"]["peanutos"]
        env = dict(os.environ)
        env.update(server.get("env", {}))
        self.proc = subprocess.Popen([server["command"], *server["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True)
        self.next_id = 0
        self.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake", "version": "0"}})
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.proc.stdin.flush()
        self.tools = [t["name"] for t in self.call("tools/list", {})["tools"]]

    def call(self, method, params):
        self.next_id += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        while True:
            reply = json.loads(self.proc.stdout.readline())
            if reply.get("id") == self.next_id:
                return reply.get("result") or reply

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=5)


def stream_text(text, index=0):
    out({"type": "stream_event", "event": {"type": "content_block_start", "index": index, "content_block": {"type": "text", "text": ""}}, "parent_tool_use_id": None})
    for word in text.split(" "):
        out({"type": "stream_event", "event": {"type": "content_block_delta", "index": index, "delta": {"type": "text_delta", "text": word + " "}}, "parent_tool_use_id": None})
        time.sleep(0.01)
    out({"type": "stream_event", "event": {"type": "content_block_stop", "index": index}, "parent_tool_use_id": None})


def main():
    if sys.argv[1:3] == ["auth", "status"]:
        if os.environ.get("FAKE_CLAUDE_LOGGED_OUT"):
            print(json.dumps({"loggedIn": False, "authMethod": "none"}))
            return 1
        print(json.dumps({"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "max", "email": "peanut@example.com"}))
        return 0
    if "-p" not in sys.argv:
        print("fake claude: only -p and auth status", file=sys.stderr)
        return 2

    line = sys.stdin.readline()
    content = json.loads(line)["message"]["content"] if line.strip() else []
    with open(os.path.expanduser("~/fake-claude-input.json"), "w") as f:
        json.dump(content, f)  # so tests can check what Peanut sent
    prompt = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    session = arg("--resume") or str(uuid.uuid4())
    mode = arg("--permission-mode", "default")
    with open(os.path.expanduser("~/fake-claude-args.json"), "w") as f:
        json.dump(sys.argv[1:], f)  # so tests can check the flags Peanut passed
    requested = arg("--model", "default")
    model = requested if requested.startswith("claude-") else "claude-opus-5-5"
    if "fallback" in prompt:
        model = "claude-opus-5-5"  # as if the picked model weren't available
    failed = (os.environ.get("FAKE_MCP_FAILED") or "").split(",")
    servers = [{"name": name, "status": "failed" if name in failed else "connected"}
               for name in json.loads(arg("--mcp-config", "{}")).get("mcpServers", {})]
    out({"type": "system", "subtype": "init", "session_id": session, "model": model, "permissionMode": mode, "tools": ["Bash"], "mcp_servers": servers})

    project = os.path.join(os.path.expanduser("~/.claude/projects"), "-fake-peanut-workspace")
    os.makedirs(project, exist_ok=True)
    transcript = open(os.path.join(project, session + ".jsonl"), "a")
    transcript.write(json.dumps({"type": "user", "message": {"role": "user", "content": content or [{"type": "text", "text": prompt}]}}) + "\n")

    if "fail" in prompt:
        out({"type": "result", "subtype": "success", "is_error": True, "result": "Invalid API key · Please run /login", "session_id": session})
        return 1

    if "picture" in prompt:
        out({"type": "stream_event", "event": {"type": "message_start", "message": {}}, "parent_tool_use_id": None})
        tool_id = "toolu_" + uuid.uuid4().hex[:12]
        shot = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": tool_id, "name": "mcp__peanutos__screenshot", "input": {}}]}, "parent_tool_use_id": None, "session_id": session}
        out(shot)
        transcript.write(json.dumps(shot) + "\n")
        pixel = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8/58BAwAI/AL+hc2rNAAAAABJRU5ErkJggg=="
        result = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": pixel}}, {"type": "text", "text": "Screenshot (screen)."}]}]}, "parent_tool_use_id": None, "session_id": session}
        out(result)
        transcript.write(json.dumps(result) + "\n")
        transcript.close()
        out({"type": "result", "subtype": "success", "is_error": False, "result": "", "session_id": session})
        return 0

    if "think" in prompt:
        # Like real Claude Code with thinking on: one API message (with an id), a thinking block at
        # index 0 and the text at index 1, and a separate "assistant" message per block, each with
        # its one block at index 0.
        mid = "msg_" + uuid.uuid4().hex[:12]
        out({"type": "stream_event", "event": {"type": "message_start", "message": {"id": mid}}, "parent_tool_use_id": None})
        out({"type": "stream_event", "event": {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}}, "parent_tool_use_id": None})
        out({"type": "stream_event", "event": {"type": "content_block_stop", "index": 0}, "parent_tool_use_id": None})
        out({"type": "assistant", "message": {"id": mid, "role": "assistant", "content": [{"type": "thinking", "thinking": "Hmm."}]}, "parent_tool_use_id": None, "session_id": session})
        stream_text("Thought about it.", index=1)
        done = {"type": "assistant", "message": {"id": mid, "role": "assistant", "content": [{"type": "text", "text": "Thought about it."}]}, "parent_tool_use_id": None, "session_id": session}
        out(done)
        transcript.write(json.dumps(done) + "\n")
        transcript.close()
        out({"type": "result", "subtype": "success", "is_error": False, "result": "Thought about it.", "session_id": session})
        return 0

    if "quick" in prompt:
        out({"type": "stream_event", "event": {"type": "message_start", "message": {}}, "parent_tool_use_id": None})
        stream_text("Done.")
        done = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "Done."}]}, "parent_tool_use_id": None, "session_id": session}
        out(done)
        transcript.write(json.dumps(done) + "\n")
        transcript.close()
        out({"type": "result", "subtype": "success", "is_error": False, "result": "Done.", "session_id": session})
        return 0

    first = "Sure! Let me **check** your home folder."
    out({"type": "stream_event", "event": {"type": "message_start", "message": {}}, "parent_tool_use_id": None})
    stream_text(first)
    tool_id = "toolu_" + uuid.uuid4().hex[:12]
    command = {"command": "ls -la ~", "description": "List the files in your home folder"}
    out({"type": "stream_event", "event": {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": tool_id, "name": "Bash", "input": {}}}, "parent_tool_use_id": None})
    assistant = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": first}, {"type": "tool_use", "id": tool_id, "name": "Bash", "input": command}]}, "parent_tool_use_id": None, "session_id": session}
    out(assistant)
    transcript.write(json.dumps(assistant) + "\n")

    if "slow" in prompt:
        time.sleep(30)

    mcp = Mcp(arg("--mcp-config"))
    tool_name = (arg("--permission-prompt-tool") or "").split("__")[-1]
    answer = json.loads(mcp.call("tools/call", {"name": tool_name, "arguments": {"tool_name": "Bash", "input": command, "tool_use_id": tool_id}})["content"][0]["text"])
    mcp.close()
    allowed = answer.get("behavior") == "allow"
    result_text = "Desktop\nDocuments\nDownloads\nGames" if allowed else answer.get("message", "denied")
    tool_result = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": result_text, "is_error": not allowed}]}, "parent_tool_use_id": None, "session_id": session}
    out(tool_result)
    transcript.write(json.dumps(tool_result) + "\n")

    final = "You have **Desktop**, Documents, Downloads and a `Games` folder." if allowed else "Okay, I won't look. Want me to do something else?"
    out({"type": "stream_event", "event": {"type": "message_start", "message": {}}, "parent_tool_use_id": None})
    stream_text(final)
    assistant2 = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": final}]}, "parent_tool_use_id": None, "session_id": session}
    out(assistant2)
    transcript.write(json.dumps(assistant2) + "\n")
    transcript.close()
    out({"type": "result", "subtype": "success", "is_error": False, "result": final, "session_id": session, "total_cost_usd": 0.01})
    return 0


if __name__ == "__main__":
    sys.exit(main())
