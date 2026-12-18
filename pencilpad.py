#!/usr/bin/env python3
"""PencilPad: draw or annotate on your iPad with Apple Pencil; every sketch lands on your Mac.

  python3 pencilpad.py                       start the server and print the address to open on the iPad
  python3 pencilpad.py wait [s]              wait (default 900 s) for the next sketch, then print its path
  python3 pencilpad.py ask "question" [--image FILE | --screen] [--timeout S] [--no-wait] [--json]
                                             send a question (and a picture) to the iPad and wait for the
                                             annotated reply; any agent with a shell can use this
  python3 pencilpad.py show FILE|--screen ["caption"]
                                             put a picture on the iPad without waiting

Sketches are saved to sketches/ next to this file (latest.png is always the newest one)
and copied to the Mac clipboard, ready to paste. From the iPad you can also send a prompt,
with the canvas attached, straight into a T3 Code thread (the Agent button).
"""
import argparse
import base64
import datetime
import json
import os
import pathlib
import re
import secrets
import shutil
import sqlite3
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HOME = pathlib.Path(__file__).resolve().parent
OUT = HOME / "sketches"
LATEST = OUT / "latest.png"
PORT = int(os.environ.get("PENCILPAD_PORT", "8765"))
MAX_BODY = 80 * 1024 * 1024
MAX_FETCH = 25 * 1024 * 1024
SKETCH_NAME = re.compile(r"^sketch-\d{8}-\d{6}(-\d+)?\.png$")
IMAGE_SIGS = [(b"\x89PNG", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"), (b"<svg", "image/svg+xml"), (b"<?xml", "image/svg+xml")]
INBOX = HOME / "inbox"
ITEM_ID = re.compile(r"^[a-z0-9]{12}$")
THREAD_ID = re.compile(r"^(?:[a-z]+:)?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")  # may carry a prefix such as mcp:
AGENTS = os.environ.get("PENCILPAD_AGENTS", "1") != "0"  # set to 0 to turn off sending prompts to T3 Code
TOKEN = ""
CHANGED = threading.Condition()  # notified whenever an inbox item is answered
WAITERS = {}  # inbox item id -> number of agents currently waiting on it


_plain_connect = socket.create_connection


def _quick_connect(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, **kw):
    """Try each IPv6/IPv4 address for a few seconds instead of the full timeout.

    On networks whose IPv6 doesn't work, the stock behaviour waits out the whole timeout on
    every IPv6 address before trying IPv4, which made image downloads take 30 s.
    """
    host, port = address
    try:
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    except OSError:
        return _plain_connect(address, timeout, source_address, **kw)
    v6 = [i for i in infos if i[0] == socket.AF_INET6]
    v4 = [i for i in infos if i[0] != socket.AF_INET6]
    order = [i for pair in zip(v4, v6) for i in pair] + v4[len(v6):] + v6[len(v4):]
    full = timeout if isinstance(timeout, (int, float)) else None
    err = None
    for family, kind, proto, _, addr in order:
        s = socket.socket(family, kind, proto)
        try:
            s.settimeout(min(3, full) if full else 3)
            if source_address:
                s.bind(source_address)
            s.connect(addr)
            s.settimeout(full)
            return s
        except OSError as e:
            err = e
            s.close()
    raise err or OSError(f"could not connect to {host}")


socket.create_connection = _quick_connect  # only affects this server process


def load_token():
    """A short secret kept between runs, so a bookmark or Home Screen icon on the iPad keeps working."""
    f = HOME / ".token"
    if f.exists() and f.read_text().strip():
        return f.read_text().strip()
    t = secrets.token_urlsafe(6)
    f.write_text(t)
    f.chmod(0o600)
    return t


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent; this just picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def local_hostname():
    r = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True)
    return (r.stdout.strip() or socket.gethostname().split(".")[0]) + ".local"


def osa(script):
    subprocess.run(["osascript", "-e", script], capture_output=True)


def save_sketch(data, quiet=False):
    """Store a PNG from the iPad as sketches/sketch-<time>.png, update latest.png, copy it to the clipboard."""
    OUT.mkdir(parents=True, exist_ok=True)
    stem = datetime.datetime.now().strftime("sketch-%Y%m%d-%H%M%S")
    name, n = stem + ".png", 1
    while (OUT / name).exists():
        n += 1
        name = f"{stem}-{n}.png"
    f = OUT / name
    f.write_bytes(data)
    tmp = OUT / ".latest.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, LATEST)
    osa(f'set the clipboard to (read (POSIX file "{f}") as «class PNGf»)')
    if not quiet:
        osa(f'display notification "{name} saved and copied to the clipboard" with title "PencilPad"')
    print(f"saved {f}", flush=True)
    return f


def capture_screen():
    """PNG bytes of the Mac's main screen, or None (Screen Recording not allowed for this terminal)."""
    with tempfile.TemporaryDirectory() as d:
        f = pathlib.Path(d) / "screen.png"
        r = subprocess.run(["screencapture", "-x", "-m", "-t", "png", str(f)], capture_output=True)
        if r.returncode or not f.exists() or f.stat().st_size == 0:
            return None
        return f.read_bytes()


def png_from(value):
    """Decode a base64 PNG (optionally a data: URL) sent as JSON."""
    if not value:
        return None
    if value.startswith("data:"):
        value = value.split(",", 1)[-1]
    data = base64.b64decode(value)
    if not data.startswith(b"\x89PNG"):
        raise ValueError("expected a PNG image")
    return data


# ---- inbox: questions and pictures that agents send to the iPad ----

def load_item(item_id):
    f = INBOX / f"{item_id}.json"
    if not ITEM_ID.match(item_id or "") or not f.is_file():
        return None
    return json.loads(f.read_text())


def store_item(item):
    INBOX.mkdir(parents=True, exist_ok=True)
    tmp = INBOX / f".{item['id']}.tmp"
    tmp.write_text(json.dumps(item, indent=1))
    os.replace(tmp, INBOX / f"{item['id']}.json")


def pending_items():
    items = []
    for f in INBOX.glob("*.json"):
        try:
            it = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if it.get("status") == "pending":
            items.append({k: it.get(k) for k in ("id", "prompt", "from", "created", "image", "thread", "wait")})
    return sorted(items, key=lambda i: i["created"])


# ---- T3 Code: send prompts from the iPad to agent threads ----

def t3_cli():
    for c in (os.environ.get("T3CODE_CLI_PATH"), shutil.which("t3"), str(pathlib.Path.home() / ".t3/bin/t3"), str(pathlib.Path.home() / ".local/bin/t3")):
        if c and os.access(c, os.X_OK):
            return c
    return None


def t3(args, stdin=None, timeout=60):
    cli = t3_cli()
    if not cli:
        raise RuntimeError("The t3 command was not found. Install T3 Code's command line (t3 install).")
    r = subprocess.run([cli, *args], input=stdin, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError((r.stderr or r.stdout or f"t3 {args[0]} failed").strip()[-400:])
    return r.stdout


def t3_projects(limit=8):
    """Recent T3 Code projects. T3 has no "project list" command yet, so this reads its state file read-only."""
    db = pathlib.Path(os.environ.get("T3CODE_HOME", pathlib.Path.home() / ".t3")) / "userdata" / "statev2.sqlite"
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2)
    try:
        rows = con.execute(
            "select project_id, title, workspace_root from projection_projects "
            "where deleted_at is null and archived_at is null order by updated_at desc limit ?", (limit,)).fetchall()
    finally:
        con.close()
    return [{"id": r[0], "title": r[1], "root": r[2]} for r in rows]


_targets_cache = {"at": 0, "data": None}


def t3_targets():
    if time.time() - _targets_cache["at"] < 8 and _targets_cache["data"]:
        return _targets_cache["data"]
    projects = t3_projects()

    def threads_of(p):
        try:
            ts = json.loads(t3(["thread", "list", "--project", p["id"], "--json"], timeout=20))
        except Exception:
            ts = []
        ts = [t for t in ts if not t.get("parentThreadId")]
        ts.sort(key=lambda t: t.get("updatedAt") or "", reverse=True)
        p["threads"] = [{"id": t["threadId"], "title": t.get("title") or "Untitled", "status": t.get("status"),
                         "model": t.get("model"), "provider": t.get("providerInstanceId"),
                         "updated": t.get("updatedAt")} for t in ts[:10]]

    workers = [threading.Thread(target=threads_of, args=(p,)) for p in projects]
    for w in workers:
        w.start()
    for w in workers:
        w.join()
    latest = lambda p: max([t["updated"] or "" for t in p["threads"]] or [""])
    projects.sort(key=latest, reverse=True)
    _targets_cache.update(at=time.time(), data=projects)
    return projects


def t3_show(thread):
    d = json.loads(t3(["thread", "show", thread, "--messages", "4", "--json"], timeout=20))
    th = d.get("thread") or {}
    last = next((m for m in reversed(d.get("messages") or []) if m.get("role") == "assistant"), None)
    return {"thread": thread, "title": th.get("title"), "status": th.get("status"), "link": th.get("link"),
            "latestRun": th.get("latestRunId"), "pending": th.get("pendingRequestCount") or 0,
            "reply": last and last.get("text"), "replyRun": last and last.get("runId")}


def sketch_note(path):
    return (f"[Sketch from PencilPad on my iPad: {path}\n"
            " Open this image file to see what I drew.]")


def t3_deliver(thread, text):
    """Send text to a thread; a busy thread gets it as its next turn."""
    t3(["thread", "send", thread, "-"], stdin=text)
    print(f"sent to T3 thread {thread}", flush=True)


def deliver_late_reply(item):
    """Nobody is waiting for this answer any more: post it into the asking agent's thread instead."""
    time.sleep(3)  # a waiting agent re-polls every few minutes; give it a moment to reconnect
    with CHANGED:
        if WAITERS.get(item["id"]):
            return
    r = item["reply"]
    text = f'PencilPad: here is my answer to your question "{item["prompt"][:300]}".\n\n'
    text += (r.get("text") or "(no note)") + "\n\n"
    if r.get("path"):
        text += sketch_note(r["path"])
    try:
        t3_deliver(item["thread"], text)
    except Exception as e:
        print(f"could not send the reply to thread {item['thread']}: {e}", flush=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "PencilPad"

    def log_message(self, fmt, *args):
        pass

    def authed(self):
        key = parse_qs(urlparse(self.path).query).get("k", [""])[0]
        if secrets.compare_digest(key, TOKEN):
            return True
        self.send_error(403, "Wrong or missing key: open the exact address PencilPad printed on your Mac.")
        return False

    def reply(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, obj, code=200):
        self.reply(code, json.dumps(obj).encode(), "application/json")

    def query(self, name, default=""):
        return parse_qs(urlparse(self.path).query).get(name, [default])[0]

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/favicon.ico":
            return self.send_error(404)
        if not self.authed():
            return
        if path == "/":
            return self.reply(200, (HOME / "pad.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/list":
            files = sorted(OUT.glob("sketch-*.png"), key=lambda p: p.stat().st_mtime, reverse=True)
            names = [p.name for p in files[:60]]
            return self.send_json(names)
        if path == "/file":
            name = self.query("name")
            f = OUT / name
            if not SKETCH_NAME.match(name) or not f.is_file():
                return self.send_error(404)
            return self.reply(200, f.read_bytes(), "image/png")
        if path == "/fetch":
            return self.fetch_image(self.query("url"))
        if path == "/screenshot":
            data = capture_screen()
            if not data:
                msg = b"Screen capture failed. Allow Screen Recording for your terminal app in System Settings > Privacy & Security."
                return self.reply(500, msg, "text/plain; charset=utf-8")
            return self.reply(200, data, "image/png")
        if path == "/inbox":
            return self.send_json({"items": pending_items(), "agents": AGENTS and bool(t3_cli())})
        if path == "/inbox/image":
            item_id = self.query("id")
            f = INBOX / f"{item_id}.png"
            if not ITEM_ID.match(item_id) or not f.is_file():
                return self.send_error(404)
            return self.reply(200, f.read_bytes(), "image/png")
        if path == "/wait":
            return self.wait_for_answer(self.query("id"), float(self.query("timeout", "300") or 300))
        if path in ("/t3/targets", "/t3/show"):
            if not AGENTS:
                return self.send_json({"error": "Sending to agents is turned off (PENCILPAD_AGENTS=0)."}, 403)
            try:
                if path == "/t3/targets":
                    return self.send_json({"projects": t3_targets()})
                thread = self.query("thread")
                if not THREAD_ID.match(thread):
                    return self.send_json({"error": "bad thread id"}, 400)
                return self.send_json(t3_show(thread))
            except Exception as e:
                return self.send_json({"error": str(e)}, 502)
        self.send_error(404)

    def wait_for_answer(self, item_id, timeout):
        """Long poll used by agents: returns the item once the iPad answers it, or 204 after the timeout."""
        if not load_item(item_id):
            return self.send_error(404)
        end = time.time() + max(1.0, min(timeout, 600))
        with CHANGED:
            WAITERS[item_id] = WAITERS.get(item_id, 0) + 1
            try:
                while True:
                    item = load_item(item_id)
                    if item["status"] != "pending" or time.time() >= end:
                        break
                    CHANGED.wait(min(5, end - time.time()))
            finally:
                WAITERS[item_id] -= 1
        if item["status"] == "pending":
            self.send_response(204)
            self.end_headers()
            return
        self.send_json(item)

    def fetch_image(self, url):
        """Download an image for the iPad (Safari can't read other sites' images directly)."""
        if not re.match(r"^https?://", url, re.I):
            return self.reply(400, b"Only http and https image addresses work.", "text/plain; charset=utf-8")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (PencilPad image fetch)", "Accept": "image/*,*/*;q=0.5"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read(MAX_FETCH + 1)
                ctype = (r.headers.get_content_type() or "").lower()
        except Exception as e:  # network errors, 404s, bad certificates
            return self.reply(502, f"Download failed: {e}".encode(), "text/plain; charset=utf-8")
        if len(data) > MAX_FETCH:
            return self.reply(413, b"That image is larger than 25 MB.", "text/plain; charset=utf-8")
        sniffed = next((t for sig, t in IMAGE_SIGS if data.startswith(sig)), None)
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            sniffed = "image/webp"
        if not sniffed and not ctype.startswith("image/"):
            return self.reply(415, b"That address is a web page, not an image. Copy the image itself, or its image address.", "text/plain; charset=utf-8")
        self.reply(200, data, sniffed or ctype)

    def read_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            self.send_error(413)
            return None
        return self.rfile.read(n)

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/save", "/push", "/reply", "/t3/send"):
            return self.send_error(404)
        if not self.authed():
            return
        data = self.read_body()
        if data is None:
            return
        if path == "/save":
            if not data.startswith(b"\x89PNG"):
                return self.send_error(400, "Expected a PNG image")
            f = save_sketch(data)
            return self.send_json({"path": str(f), "name": f.name})
        try:
            body = json.loads(data)
        except ValueError:
            return self.send_json({"error": "expected JSON"}, 400)
        try:
            if path == "/push":
                return self.push(body)
            if path == "/reply":
                return self.answer(body)
            return self.send_to_t3(body)
        except ValueError as e:
            return self.send_json({"error": str(e)}, 400)
        except Exception as e:
            return self.send_json({"error": str(e)}, 502)

    def push(self, body):
        """An agent sends a question, optionally with a picture, to the iPad."""
        prompt = str(body.get("prompt") or "").strip()[:4000]
        png = png_from(body.get("image"))
        if body.get("screen"):
            png = capture_screen()
            if not png:
                raise ValueError("Screen capture failed. Allow Screen Recording for the app running PencilPad.")
        if not prompt and not png:
            raise ValueError("send a prompt, a picture, or both")
        thread = str(body.get("thread") or "")
        item = {"id": secrets.token_hex(6), "prompt": prompt, "from": str(body.get("from") or "Agent")[:60],
                "thread": thread if THREAD_ID.match(thread) else None, "image": bool(png),
                "wait": bool(body.get("wait", True)), "created": time.time(), "status": "pending", "reply": None}
        INBOX.mkdir(parents=True, exist_ok=True)
        if png:
            (INBOX / f"{item['id']}.png").write_bytes(png)
        store_item(item)
        osa(f'display notification {json.dumps(prompt[:120] or "New picture")} with title "PencilPad: {item["from"]}"')
        print(f"inbox {item['id']} from {item['from']}: {prompt[:80]}", flush=True)
        self.send_json({"id": item["id"]})

    def answer(self, body):
        """The iPad answers an inbox item with a note, a sketch, or both (or dismisses it)."""
        with CHANGED:
            item = load_item(str(body.get("id") or ""))
            if not item:
                return self.send_json({"error": "That question is gone."}, 404)
            if item["status"] != "pending":
                return self.send_json({"error": "That question was already answered."}, 409)
            dismissed = bool(body.get("dismiss"))
            png = None if dismissed else png_from(body.get("png"))
            f = save_sketch(png, quiet=True) if png else None
            item["status"] = "dismissed" if dismissed else "answered"
            item["reply"] = {"text": str(body.get("text") or "").strip()[:8000], "path": str(f) if f else None,
                             "name": f.name if f else None, "at": time.time()}
            store_item(item)
            CHANGED.notify_all()
            waiting = WAITERS.get(item["id"], 0) > 0
        to = "agent" if waiting else None
        if not waiting and not dismissed and item.get("thread") and AGENTS and t3_cli():
            threading.Thread(target=deliver_late_reply, args=(item,), daemon=True).start()
            to = "thread"
        self.send_json({"ok": True, "to": to, "name": f.name if f else None})

    def send_to_t3(self, body):
        """The iPad sends a prompt (and the canvas) to a T3 Code thread, or starts a new thread."""
        if not AGENTS:
            return self.send_json({"error": "Sending to agents is turned off (PENCILPAD_AGENTS=0)."}, 403)
        text = str(body.get("text") or "").strip()
        png = png_from(body.get("png"))
        if not text and not png:
            raise ValueError("write a prompt or attach the canvas")
        f = save_sketch(png, quiet=True) if png else None
        message = (text or "Here is a sketch.") + ("\n\n" + sketch_note(f) if f else "")
        thread, project = str(body.get("thread") or ""), str(body.get("project") or "")
        if thread:
            if not THREAD_ID.match(thread):
                raise ValueError("bad thread id")
            before = t3_show(thread).get("latestRun")
            t3_deliver(thread, message)
        else:
            if not THREAD_ID.match(project):
                raise ValueError("pick a thread or a project")
            args = ["thread", "start", project, "-", "--generate-title", "--json"]
            try:
                out = t3(args, stdin=message)
            except RuntimeError as e:
                if "default model" not in str(e):
                    raise
                # The project has no default model: reuse the newest thread's model,
                # from this project if it has threads, otherwise from any project.
                projects = t3_targets()
                here = [t for p in projects if p["id"] == project for t in p["threads"]]
                anywhere = sorted((t for p in projects for t in p["threads"]), key=lambda t: t["updated"] or "", reverse=True)
                pick = next((t for t in here + anywhere if t.get("provider") and t.get("model")), None)
                if not pick:
                    raise
                out = t3(args + ["--provider", pick["provider"], "--model", pick["model"]], stdin=message)
            try:
                thread = json.loads(out)["threadId"]
            except (ValueError, KeyError, TypeError):
                thread = (re.findall(r"(?:[a-z]+:)?[0-9a-f]{8}-[0-9a-f-]{27}", out) or [""])[-1]
            before = None
            print(f"started T3 thread {thread}", flush=True)
        _targets_cache["at"] = 0
        self.send_json({"ok": True, "thread": thread, "before": before, "name": f.name if f else None})


def serve():
    global TOKEN
    TOKEN = load_token()
    OUT.mkdir(parents=True, exist_ok=True)
    INBOX.mkdir(parents=True, exist_ok=True)
    try:
        httpd = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    except OSError:
        sys.exit(f"Port {PORT} is busy (is PencilPad already running?). Set PENCILPAD_PORT to use another.")
    print("PencilPad is running. On your iPad (same Wi-Fi), open in Safari:\n")
    print(f"   http://{local_hostname()}:{PORT}/?k={TOKEN}")
    print(f"   http://{lan_ip()}:{PORT}/?k={TOKEN}   (if the first one doesn't load)\n")
    print("Tip: Share > Add to Home Screen gives you a full-screen app icon.")
    print(f"Sketches go to {OUT}  (newest: latest.png).")
    if AGENTS and t3_cli():
        print("Agent button: send prompts and sketches from the iPad into T3 Code threads.")
    print('Agents can send you pictures: python3 pencilpad.py ask "question" --screen')
    print("Ctrl+C to stop.\n", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


def wait(timeout):
    before = LATEST.stat().st_mtime if LATEST.exists() else 0
    end = time.time() + timeout
    while time.time() < end:
        if LATEST.exists() and LATEST.stat().st_mtime > before:
            newest = max(OUT.glob("sketch-*.png"), key=lambda p: p.stat().st_mtime)
            print(newest)
            return 0
        time.sleep(0.5)
    print("No sketch arrived before the timeout.", file=sys.stderr)
    return 1


# ---- client side: used by `ask`/`show` and by pencilpad_mcp.py ----

def call(path, body=None, timeout=30):
    """Talk to the running PencilPad server on this Mac. Returns (status, parsed JSON or None)."""
    sep = "&" if "?" in path else "?"
    url = f"http://127.0.0.1:{PORT}{path}{sep}k={urllib.parse.quote(load_token())}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"error": raw.decode(errors="replace").strip() or f"HTTP {e.code}"}
    except (urllib.error.URLError, ConnectionError, socket.timeout) as e:
        raise RuntimeError("PencilPad is not running on this Mac. Start it with `python3 pencilpad.py` "
                           "(or double-click PencilPad.command), then open it on the iPad.") from e


def sender_label():
    if os.environ.get("PENCILPAD_FROM"):
        return os.environ["PENCILPAD_FROM"]
    env = os.environ
    name = ("Claude" if env.get("CLAUDECODE") else "Codex" if any(k.startswith("CODEX_") for k in env)
            else "Gemini" if env.get("GEMINI_CLI") else "Agent")
    thread = env.get("T3CODE_THREAD_ID")
    if thread and t3_cli():
        try:
            title = t3_show(thread).get("title")
            if title:
                name += " · " + title
        except Exception:
            pass
    return name[:60]


def image_png(path):
    """PNG bytes of an image file; other formats (JPEG, HEIC, ...) are converted with sips."""
    path = pathlib.Path(path).expanduser()
    data = path.read_bytes()
    if data.startswith(b"\x89PNG"):
        return data
    with tempfile.TemporaryDirectory() as d:
        out = pathlib.Path(d) / "image.png"
        r = subprocess.run(["sips", "-s", "format", "png", str(path), "--out", str(out)], capture_output=True)
        if r.returncode or not out.exists():
            raise RuntimeError(f"Could not read {path} as an image.")
        return out.read_bytes()


def ensure_server():
    """Start the PencilPad server in the background if it isn't running. True if it was started now."""
    try:
        call("/inbox", timeout=3)
        return False
    except RuntimeError:
        pass
    log = open(HOME / "pencilpad.log", "a")
    subprocess.Popen([sys.executable, str(HOME / "pencilpad.py")], cwd=HOME, stdin=subprocess.DEVNULL,
                     stdout=log, stderr=log, start_new_session=True)
    for _ in range(40):
        time.sleep(0.25)
        try:
            call("/inbox", timeout=2)
            return True
        except RuntimeError:
            pass
    raise RuntimeError(f"Could not start PencilPad; see {HOME / 'pencilpad.log'}")


def push(prompt="", image=None, screen=False, wait=True, sender=None, thread=None):
    """Put a question (and a picture) on the iPad. Returns the inbox item id."""
    ensure_server()
    body = {"prompt": prompt, "from": sender or sender_label(), "screen": bool(screen), "wait": wait,
            "thread": thread if thread is not None else os.environ.get("T3CODE_THREAD_ID", "")}
    if image:
        body["image"] = base64.b64encode(image_png(image)).decode()
    status, d = call("/push", body, timeout=60)
    if status != 200:
        raise RuntimeError((d or {}).get("error") or f"PencilPad answered {status}")
    return d["id"]


def wait_answer(item_id, timeout=900):
    """Block until the iPad answers item_id. Returns the item, or None on timeout."""
    end = time.time() + timeout
    while True:
        left = end - time.time()
        if left <= 0:
            return None
        chunk = max(1, min(left, 300))
        status, d = call(f"/wait?id={item_id}&timeout={chunk:.0f}", timeout=chunk + 30)
        if status == 200:
            return d
        if status != 204:
            raise RuntimeError((d or {}).get("error") or f"PencilPad answered {status}")


def cli(cmd, argv):
    ap = argparse.ArgumentParser(prog=f"pencilpad.py {cmd}", description=(
        "Send a question and a picture to the iPad, then wait for the annotated reply." if cmd == "ask"
        else "Put a picture (and a caption) on the iPad without waiting."))
    if cmd == "ask":
        ap.add_argument("prompt", help="what you want to ask; shown above the picture on the iPad")
        ap.add_argument("--image", help="an image file to annotate (PNG, JPEG, HEIC, ...)")
    else:
        ap.add_argument("image", nargs="?", help="an image file to show")
        ap.add_argument("prompt", nargs="?", default="", help="a caption")
    ap.add_argument("--screen", action="store_true", help="send a screenshot of the Mac's screen")
    ap.add_argument("--from", dest="sender", help="name shown on the iPad (default: the agent and its T3 thread)")
    ap.add_argument("--thread", help="T3 Code thread for late replies (default: $T3CODE_THREAD_ID)")
    if cmd == "ask":
        ap.add_argument("--timeout", type=float, default=900, help="seconds to wait (default 900)")
        ap.add_argument("--no-wait", action="store_true", help="return at once; a late reply goes to the T3 thread")
        ap.add_argument("--json", action="store_true", help="print the answer as JSON")
    a = ap.parse_args(argv)
    if cmd == "show" and not a.image and not a.screen:
        ap.error("give an image file or --screen")
    wait_now = cmd == "ask" and not a.no_wait
    try:
        item_id = push(a.prompt, a.image, a.screen, wait=wait_now, sender=a.sender, thread=a.thread)
        if not wait_now:
            print(f"Sent to the iPad (id {item_id}).")
            return 0
        print(f"Waiting for an answer on the iPad (id {item_id})…", file=sys.stderr, flush=True)
        item = wait_answer(item_id, a.timeout)
    except RuntimeError as e:
        print(e, file=sys.stderr)
        return 1
    if item is None:
        print(f"No answer within {a.timeout:.0f} s (id {item_id}).", file=sys.stderr)
        if (a.thread or os.environ.get("T3CODE_THREAD_ID")) and t3_cli():
            print("When it is answered, the reply will be posted into this T3 Code thread.", file=sys.stderr)
        return 2
    r = item["reply"] or {}
    if a.json:
        print(json.dumps({"status": item["status"], "text": r.get("text"), "sketch": r.get("path")}, indent=1))
    elif item["status"] == "dismissed":
        print("Dismissed on the iPad without an answer.")
    else:
        print("Answered on the iPad.")
        print("Note: " + (r.get("text") or "(none)"))
        if r.get("path"):
            print("Sketch: " + r["path"])
    return 3 if item["status"] == "dismissed" else 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "wait":
        sys.exit(wait(float(sys.argv[2]) if len(sys.argv) > 2 else 900))
    if command in ("ask", "show"):
        sys.exit(cli(command, sys.argv[2:]))
    if command in ("-h", "--help", "help"):
        sys.exit(print(__doc__))
    serve()
