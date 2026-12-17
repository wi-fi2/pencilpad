#!/usr/bin/env python3
"""PencilPad: draw or annotate on your iPad with Apple Pencil; every sketch lands on your Mac.

  python3 pencilpad.py           start the server and print the address to open on the iPad
  python3 pencilpad.py wait [s]  wait (default 900 s) for the next sketch, then print its path

Sketches are saved to sketches/ next to this file (latest.png is always the newest one)
and copied to the Mac clipboard, ready to paste.
"""
import datetime
import json
import os
import pathlib
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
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
TOKEN = ""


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
            return self.reply(200, json.dumps(names).encode(), "application/json")
        if path == "/file":
            name = parse_qs(urlparse(self.path).query).get("name", [""])[0]
            f = OUT / name
            if not SKETCH_NAME.match(name) or not f.is_file():
                return self.send_error(404)
            return self.reply(200, f.read_bytes(), "image/png")
        if path == "/fetch":
            return self.fetch_image(parse_qs(urlparse(self.path).query).get("url", [""])[0])
        if path == "/screenshot":
            with tempfile.TemporaryDirectory() as d:
                f = pathlib.Path(d) / "screen.png"
                r = subprocess.run(["screencapture", "-x", "-m", "-t", "png", str(f)], capture_output=True)
                if r.returncode or not f.exists() or f.stat().st_size == 0:
                    msg = b"Screen capture failed. Allow Screen Recording for your terminal app in System Settings > Privacy & Security."
                    return self.reply(500, msg, "text/plain; charset=utf-8")
                return self.reply(200, f.read_bytes(), "image/png")
        self.send_error(404)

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

    def do_POST(self):
        if urlparse(self.path).path != "/save":
            return self.send_error(404)
        if not self.authed():
            return
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self.send_error(413)
        data = self.rfile.read(n)
        if not data.startswith(b"\x89PNG"):
            return self.send_error(400, "Expected a PNG image")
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
        osa(f'display notification "{name} saved and copied to the clipboard" with title "PencilPad"')
        print(f"saved {f}", flush=True)
        self.reply(200, json.dumps({"path": str(f), "name": name}).encode(), "application/json")


def serve():
    global TOKEN
    TOKEN = load_token()
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        httpd = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    except OSError:
        sys.exit(f"Port {PORT} is busy (is PencilPad already running?). Set PENCILPAD_PORT to use another.")
    print("PencilPad is running. On your iPad (same Wi-Fi), open in Safari:\n")
    print(f"   http://{local_hostname()}:{PORT}/?k={TOKEN}")
    print(f"   http://{lan_ip()}:{PORT}/?k={TOKEN}   (if the first one doesn't load)\n")
    print("Tip: Share > Add to Home Screen gives you a full-screen app icon.")
    print(f"Sketches go to {OUT}  (newest: latest.png). Ctrl+C to stop.\n", flush=True)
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


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "wait":
        sys.exit(wait(float(sys.argv[2]) if len(sys.argv) > 2 else 900))
    serve()
