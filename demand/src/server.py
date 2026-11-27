"""Stdlib HTTP server: GET / (page), /model.js, /api/data (payload), /api/health. Read-only.

Behind the suite Caddy the module is mounted under /demand/ with handle_path, so paths arrive
stripped; the page uses relative URLs and works both locally and behind the proxy."""

import gzip
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import db
from .payload import build_payload

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(HERE, "static")
_CACHE = {}


def payload_bytes(path):
    mtime = os.path.getmtime(path)
    if _CACHE.get("mtime") != mtime:
        conn = db.connect(path)
        try:
            raw = json.dumps(
                build_payload(conn), ensure_ascii=False, separators=(",", ":")
            ).encode("utf-8")
        finally:
            conn.close()
        _CACHE.update(mtime=mtime, raw=raw, gz=gzip.compress(raw, 6))
    return _CACHE["raw"], _CACHE["gz"]


class Handler(BaseHTTPRequestHandler):
    db_path = None
    server_version = "RepuroDemand/1"

    def log_message(self, fmt, *args):
        pass

    def send(self, code, body, ctype, gz=None):
        use_gz = gz is not None and "gzip" in (
            self.headers.get("Accept-Encoding") or ""
        )
        data = gz if use_gz else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if gz is not None:
            self.send_header("Vary", "Accept-Encoding")
        if use_gz:
            self.send_header("Content-Encoding", "gzip")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            return self.static("index.html", "text/html; charset=utf-8")
        if p == "/model.js":
            return self.static("model.js", "text/javascript; charset=utf-8")
        if p == "/repuro-ci.css":
            return self.static("repuro-ci.css", "text/css; charset=utf-8")
        if p == "/logo.png":
            return self.static("logo.png", "image/png")
        if p == "/api/health":
            ok = os.path.exists(self.db_path)
            return self.send(
                200 if ok else 503, json.dumps({"ok": ok}).encode(), "application/json"
            )
        if p == "/api/data":
            if not os.path.exists(self.db_path):
                return self.send(
                    503,
                    b'{"error":"demand.db not built; run: python demand.py build --raw <dir>"}',
                    "application/json",
                )
            raw, gz = payload_bytes(self.db_path)
            return self.send(200, raw, "application/json; charset=utf-8", gz)
        return self.send(404, b"not found", "text/plain")

    def static(self, name, ctype):
        fp = os.path.join(STATIC, name)
        if not os.path.exists(fp):
            return self.send(404, b"not found", "text/plain")
        with open(fp, "rb") as f:
            return self.send(200, f.read(), ctype)


def make_server(port, db_path=None, host="127.0.0.1"):
    Handler.db_path = db_path or db.default_db_path()
    return ThreadingHTTPServer((host, port), Handler)


def serve(port, db_path=None, host="127.0.0.1"):
    srv = make_server(port, db_path, host)
    print(f"demand serving http://{host}:{port}/ (db {Handler.db_path})", flush=True)
    srv.serve_forever()
