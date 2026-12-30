"""P90 owner's local console, requiring only the Python standard library and the frozen lab."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from observe import Lab

ROOT = HERE.parent


def dump(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def page(snapshot=None):
    blob = dump(snapshot).replace("<", "\\u003c").replace("&", "\\u0026")
    html = (HERE / "index.html").read_text("utf8")
    html = html.replace("/*STYLE*/", (HERE / "style.css").read_text("utf8"))
    html = html.replace("/*APP*/", (HERE / "app.js").read_text("utf8"))
    return html.replace("/*SNAPSHOT*/", blob).encode("utf-8")


def publish(root, lab):
    data = lab.load(offline=True)
    target = root / "reports/dashboard.html"
    target.parent.mkdir(exist_ok=True)
    if not target.parent.resolve().is_relative_to(root.resolve()):
        raise ValueError("unsafe report path")
    tmp = target.with_suffix(".tmp." + secrets.token_hex(5))
    try:
        with tmp.open("xb") as f:
            f.write(page(data))
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return target


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass  # Don't print local URL capabilities.

    def reply(self, content, mime="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def events(self):
        # SQLite connections are read-only. No long read transaction. Push committed updates only.
        path = self.server.lab.home / "journal.sqlite3"
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)
        try:
            previous, last = None, 0
            while not self.server.done.is_set():
                try:
                    row = conn.execute("SELECT id FROM events ORDER BY n DESC LIMIT 1").fetchone()
                except sqlite3.OperationalError:
                    row = None
                now = time.monotonic()
                stamp = row[0] + (".pause" if any(path.parent.glob("pause-*.json")) else "") if row else None
                if stamp and stamp != previous:
                    previous = stamp
                    self.wfile.write(("data: " + previous + "\n\n").encode("ascii"))
                    last = now
                elif now - last > 20:
                    self.wfile.write(b": keepalive\n\n")
                    last = now
                self.wfile.flush()
                self.server.done.wait(1)
        finally:
            conn.close()

    def do_GET(self):
        s = self.server
        try:
            if (self.headers.get("Host") != s.authority or not self.path.startswith(s.prefix)
                    or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                return self.reply(b"Not found", "text/plain", 404)
            op = self.path[len(s.prefix):]
            if op == "":
                return self.reply(page(), "text/html")
            if op == "events":
                return self.events()
            match = re.fullmatch(r"images/(G0|R[0-9]{4,})/([XR][0-9]{3})", op)
            if op != "data" and not match:
                return self.reply(b"Not found", "text/plain", 404)
            with s.lock:
                result = s.lab.load() if op == "data" else s.lab.images(*match.groups())
            return self.reply(dump(result).encode("utf-8"))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except (ValueError, KeyError, OSError, sqlite3.Error, TypeError) as exc:
            self.close_connection = True
            self.reply(dump({"error": str(exc)[:200]}).encode("utf8"), status=409)


def make_server(lab):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.lab = lab
    server.done = threading.Event()
    server.lock = threading.Lock()
    server.prefix = "/" + secrets.token_urlsafe(22) + "/"
    server.authority = f"127.0.0.1:{server.server_port}"
    server.url = "http://" + server.authority + server.prefix
    return server


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("command", choices=["snapshot", "dashboard"], type=str.lower)
    cli.add_argument("--no-open", action="store_true")
    opts = cli.parse_args()
    lab = Lab(ROOT)
    if opts.command == "snapshot":
        print(publish(ROOT, lab))
        return
    lab.load()
    with make_server(lab) as s:
        print(s.url, flush=True)
        print("Read-only local dashboard. Close this window or press Ctrl+C to stop.", flush=True)
        if not opts.no_open:
            os.startfile(s.url)
        try:
            s.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            s.done.set()


if __name__ == "__main__":
    main()
