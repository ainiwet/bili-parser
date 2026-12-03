# -*- coding: utf-8 -*-
"""本地 Web 服务：解析页面与任务接口。"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from core import pipeline, summary  # noqa: E402

PORT = int(os.environ.get("PORT", "8765"))
HOST = os.environ.get("HOST", "127.0.0.1")
ACCESS_CODE = os.environ.get("BILI_ACCESS_CODE", "")
STATIC_DIR = os.path.join(ROOT, "static")

MIME = {
    ".html": "text/html; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _authorized(self):
        if not ACCESS_CODE:
            return True
        code = self.headers.get("X-Access-Code") or ""
        if not code:
            code = (parse_qs(urlparse(self.path).query).get("code") or [""])[0]
        return code == ACCESS_CODE

    def do_GET(self):
        path = urlparse(self.path).path
        if path.startswith("/api/") and not self._authorized():
            return self._json({"ok": False, "error": "需要访问码"}, 401)
        if path == "/api/status":
            return self._json(pipeline.state())
        if path == "/api/result":
            return self._json(pipeline.result())
        if path == "/api/download":
            return self._download()
        if path == "/api/summary-status":
            return self._json(summary.state())
        if path == "/api/summary-download":
            return self._download_file(summary.state().get("path"))
        return self._static(path)

    def do_POST(self):
        route = urlparse(self.path).path
        if not self._authorized():
            return self._json({"ok": False, "error": "需要访问码"}, 401)
        if route == "/api/summarize":
            ok, message = summary.start()
            if not ok:
                return self._json({"ok": False, "error": message}, 409)
            return self._json({"ok": True})
        if route != "/api/parse":
            return self._json({"ok": False, "error": "接口不存在"}, 404)
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except Exception:
            return self._json({"ok": False, "error": "请求格式错误"}, 400)
        url = (payload.get("url") or "").strip()
        if not url:
            return self._json({"ok": False, "error": "请先粘贴视频链接"}, 400)
        if not pipeline.start(url):
            return self._json({"ok": False, "error": "已有任务正在运行"}, 409)
        return self._json({"ok": True})

    def _static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        if path.startswith("/static/"):
            path = path[len("/static/") - 1:]
        target = os.path.abspath(os.path.join(STATIC_DIR, path.lstrip("/")))
        if not target.startswith(os.path.abspath(STATIC_DIR)) or not os.path.isfile(target):
            return self._send(404, b"Not Found", "text/plain; charset=utf-8")
        ext = os.path.splitext(target)[1].lower()
        with open(target, "rb") as f:
            body = f.read()
        self._send(200, body, MIME.get(ext, "application/octet-stream"))

    def _download(self):
        data = pipeline.result() or {}
        return self._download_file(data.get("subtitle_path"))

    def _download_file(self, file_path):
        if not file_path or not os.path.isfile(file_path):
            return self._json({"ok": False, "error": "暂无可下载文件"}, 404)
        with open(file_path, "rb") as f:
            body = f.read()
        name = os.path.basename(file_path)
        self._send(200, body, "text/plain; charset=utf-8", {
            "Content-Disposition": "attachment; filename*=UTF-8''%s" % quote(name),
        })


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("服务已启动: http://%s:%d" % (HOST, PORT), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
