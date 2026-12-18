#!/usr/bin/env python3
"""PencilPad as an MCP server, so any agent harness (Claude Code, Codex, Gemini CLI, T3 Code, ...)
can put a picture and a question on your iPad and get your handwritten answer back as an image.

  claude mcp add --scope user pencilpad -- python3 /path/to/PencilPad/pencilpad_mcp.py
  codex mcp add pencilpad -- python3 /path/to/PencilPad/pencilpad_mcp.py

Standard library only. Speaks MCP (JSON-RPC 2.0, one message per line) on stdin/stdout.
Starts the PencilPad server in the background if it is not already running.
"""
import base64
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pencilpad as pp  # noqa: E402

PROTOCOL = "2025-06-18"
OUT_LOCK = threading.Lock()
MAX_SIDE = 1600  # images returned to the model are scaled down to this many pixels on the long side

INSTRUCTIONS = """PencilPad connects you to the user's iPad, where they draw with an Apple Pencil.
Use ipad_ask when a visual answer is easier than typing: marking up a screenshot, pointing at a
part of the UI, sketching a layout or a diagram. Send a picture (image_path, or mac_screen for a
screenshot of their Mac) with a short question. The answer comes back as their annotated image
plus an optional typed note. Waiting can take minutes; if ipad_ask times out, call ipad_wait with
the id. ipad_latest_sketch returns whatever they last sent from the iPad on their own."""

TOOLS = [
    {
        "name": "ipad_ask",
        "description": "Show a question, optionally with a picture to draw on, on the user's iPad (PencilPad) "
                       "and wait for their answer: the annotated picture plus an optional typed note. Use it to "
                       "have the user mark up a screenshot, point at something, or sketch an idea.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "The question, shown above the picture. Keep it short."},
                "image_path": {"type": "string", "description": "Absolute path of an image file to annotate (PNG, JPEG, HEIC, ...)."},
                "mac_screen": {"type": "boolean", "description": "Send a screenshot of the Mac's main screen as the picture."},
                "wait_seconds": {"type": "integer", "description": "How long to wait for the answer (default 300, max 1800)."},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "ipad_show",
        "description": "Put a picture (and a caption) on the user's iPad without waiting, for example a result "
                       "to look at. Returns an id; ipad_wait returns their answer if they reply.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "A caption or question shown above the picture."},
                "image_path": {"type": "string", "description": "Absolute path of an image file."},
                "mac_screen": {"type": "boolean", "description": "Send a screenshot of the Mac's main screen."},
            },
        },
    },
    {
        "name": "ipad_wait",
        "description": "Keep waiting for the user's answer to an earlier ipad_ask or ipad_show.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "The id that ipad_ask or ipad_show returned."},
                "wait_seconds": {"type": "integer", "description": "How long to wait (default 300, max 1800)."},
            },
            "required": ["id"],
        },
    },
    {
        "name": "ipad_latest_sketch",
        "description": "Get the newest sketch the user sent from the iPad (with Send to Mac or as an answer), "
                       "with its file path and age.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def image_block(path):
    """An MCP image block for a PNG, scaled down so it doesn't flood the model's context."""
    path = pathlib.Path(path)
    data = path.read_bytes()
    with tempfile.TemporaryDirectory() as d:
        small = pathlib.Path(d) / "small.png"
        r = subprocess.run(["sips", "-Z", str(MAX_SIDE), str(path), "--out", str(small)], capture_output=True)
        if not r.returncode and small.exists() and small.stat().st_size < len(data):
            data = small.read_bytes()
    return {"type": "image", "data": base64.b64encode(data).decode(), "mimeType": "image/png"}


def text(s):
    return {"type": "text", "text": s}


def answer_content(item_id, item, waited):
    if item is None:
        note = f"No answer yet after {waited} s (id {item_id}). Call ipad_wait with this id to keep waiting."
        if os.environ.get("T3CODE_THREAD_ID"):
            note += " If you stop waiting, a later answer is posted into this T3 Code thread as a new message."
        return [text(note)]
    r = item.get("reply") or {}
    if item["status"] == "dismissed":
        return [text("The user dismissed this on the iPad without answering.")]
    out = [text("The user answered on the iPad.\nNote: " + (r.get("text") or "(none)")
                + (f"\nSketch file: {r['path']}" if r.get("path") else ""))]
    if r.get("path") and pathlib.Path(r["path"]).is_file():
        out.append(image_block(r["path"]))
    return out


def wait_seconds(args):
    return max(5, min(int(args.get("wait_seconds") or 300), 1800))


def call_tool(name, args):
    if name in ("ipad_ask", "ipad_show"):
        image, screen = args.get("image_path"), bool(args.get("mac_screen"))
        if name == "ipad_show" and not image and not screen and not args.get("prompt"):
            raise ValueError("give image_path, mac_screen, or a prompt")
        item_id = pp.push(str(args.get("prompt") or ""), image, screen, wait=name == "ipad_ask")
        if name == "ipad_show":
            return [text(f"Shown on the iPad (id {item_id}). Use ipad_wait with this id if you want their reply.")]
        secs = wait_seconds(args)
        return answer_content(item_id, pp.wait_answer(item_id, secs), secs)
    if name == "ipad_wait":
        secs = wait_seconds(args)
        return answer_content(args["id"], pp.wait_answer(str(args["id"]), secs), secs)
    if name == "ipad_latest_sketch":
        if not pp.LATEST.exists():
            return [text("No sketch has been sent from the iPad yet.")]
        newest = max(pp.OUT.glob("sketch-*.png"), key=lambda p: p.stat().st_mtime, default=pp.LATEST)
        age = int(time.time() - newest.stat().st_mtime)
        return [text(f"Newest sketch: {newest} (sent {age // 60} min {age % 60} s ago)"), image_block(newest)]
    raise ValueError(f"unknown tool {name}")


def send(msg):
    with OUT_LOCK:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()


def handle_call(mid, params):
    try:
        content = call_tool(params.get("name"), params.get("arguments") or {})
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": content}})
    except Exception as e:  # report tool failures to the model instead of crashing the server
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [text(f"PencilPad: {e}")], "isError": True}})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
        if mid is None:
            continue  # notifications (initialized, cancelled, ...) need no reply
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": params.get("protocolVersion") or PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "pencilpad", "version": "1.1.0"},
                "instructions": INSTRUCTIONS}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            # waiting for the iPad can take minutes, so answer pings and other calls meanwhile
            threading.Thread(target=handle_call, args=(mid, params), daemon=True).start()
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}})


if __name__ == "__main__":
    main()
