#!/usr/bin/env python3
"""Điểm vào: python3 server.py  (giao diện trong static/, API phân tích, lịch sử, nhập ván)."""
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import config  # phải import trước các module khác để thiết lập thư viện
import db, importer
import jobs

TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "application/javascript; charset=utf-8"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, ctype, body):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, "application/json; charset=utf-8", json.dumps(obj).encode())

    def _sse(self, gen):
        self.send_response(200)
        for k, v in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-cache"), ("X-Accel-Buffering", "no")):
            self.send_header(k, v)
        self.end_headers()
        try:
            for event in gen:
                self.wfile.write(("data: " + json.dumps(event) + "\n\n").encode()); self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            gen.close()  # chỉ ngắt luồng theo dõi; phân tích ở nền vẫn chạy tiếp

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/api/history":
            return self._json(db.list_games())
        if u.path == "/api/stats":
            return self._json(db.stats(q.get("player", [None])[0]))
        if u.path == "/api/job":
            j = jobs.current()
            return self._json({"running": bool(j and not j.done), "kind": j.kind if j else None})
        if u.path == "/api/job/stream":
            try: start = int(q.get("from", ["0"])[0])
            except ValueError: start = 0
            return self._sse(jobs.follow(jobs.current(), start))
        if u.path == "/api/game":
            try: g = db.get(int(q.get("id", ["0"])[0]))
            except ValueError: g = None
            return self._json(g) if g else self.send_error(404)
        name = os.path.basename(u.path) or "index.html"  # basename chặn đi ra ngoài thư mục
        path, ext = os.path.join(config.STATIC, name), os.path.splitext(name)[1]
        if ext not in TYPES or not os.path.isfile(path):
            return self.send_error(404)
        self._send(200, TYPES[ext], open(path, "rb").read())

    def do_POST(self):
        try: data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except Exception: data = {}
        if self.path in ("/api/analyze", "/api/batch"):
            try:
                j = jobs.start("single" if self.path == "/api/analyze" else "batch", data)
                return self._json({"job": j.id})
            except RuntimeError as e:
                return self._json({"error": str(e)}, 409)
        if self.path == "/api/cancel":
            return self._json({"ok": jobs.cancel()})
        if self.path == "/api/delete":
            db.delete(int(data.get("id", 0))); return self._json({"ok": True})
        if self.path == "/api/import":
            try: return self._json({"games": importer.fetch(data.get("source"), data.get("query", ""), data.get("count", 10))})
            except Exception as e: return self._json({"error": str(e)}, 400)
        self.send_error(404)


if __name__ == "__main__":
    print(f"Stockfish: {config.STOCKFISH} | Threads: {config.THREADS} | Hash: {config.HASH_MB} MB | http://{config.HOST}:{config.PORT}")
    try:
        ThreadingHTTPServer((config.HOST, config.PORT), Handler).serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng.")