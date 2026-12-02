# -*- coding: utf-8 -*-
"""Edge 登录态管理：复用独立配置目录，必要时弹窗扫码，登录后通过 CDP 读取明文 Cookie。"""
import json
import os
import subprocess
import time
import urllib.request

try:
    import websocket
except ImportError:  # pragma: no cover
    websocket = None

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]


def find_edge():
    for path in EDGE_CANDIDATES:
        if os.path.exists(path):
            return path
    raise RuntimeError("未找到 Edge 浏览器，请确认已安装 Microsoft Edge")


class EdgeSession:
    """一个专用 Edge 实例，用于复用登录态和读取 Cookie。"""

    def __init__(self, profile_dir, port=9333):
        self.profile_dir = os.path.abspath(profile_dir)
        self.port = port
        self.proc = None

    # ---------- 进程 ----------
    def _version(self):
        try:
            url = "http://127.0.0.1:%d/json/version" % self.port
            with urllib.request.urlopen(url, timeout=2) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

    def launch(self, url="about:blank", visible=False):
        """启动 Edge。visible=False 时窗口移到屏幕外做静默检查。"""
        self.close()
        os.makedirs(os.path.join(self.profile_dir, "Default", "Network"), exist_ok=True)
        args = [
            find_edge(),
            "--remote-debugging-port=%d" % self.port,
            "--user-data-dir=%s" % self.profile_dir,
            "--no-first-run",
            "--no-default-browser-check",
        ]
        if visible:
            args += ["--window-position=140,90", "--window-size=1120,860"]
        else:
            args += ["--window-position=-3000,0", "--window-size=1000,800"]
        args.append(url)
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 25
        while time.time() < deadline:
            if self._version():
                return True
            time.sleep(0.5)
        raise RuntimeError("Edge 调试端口启动超时")

    def close(self):
        """按配置目录结束进程树，避免残留占用。"""
        pattern = self.profile_dir.replace("'", "''")
        script = (
            "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
            "Where-Object { $_.CommandLine -like '*%s*' } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
            % pattern)
        subprocess.run(["powershell", "-NoProfile", "-Command", script],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.proc = None
        time.sleep(1.0)

    # ---------- Cookie ----------
    def cookies(self):
        info = self._version()
        if not info:
            return {}
        conn = websocket.create_connection(info["webSocketDebuggerUrl"], timeout=10)
        try:
            conn.send(json.dumps({"id": 1, "method": "Storage.getCookies", "params": {}}))
            while True:
                msg = json.loads(conn.recv())
                if msg.get("id") == 1:
                    items = (msg.get("result") or {}).get("cookies") or []
                    return {c["name"]: c["value"] for c in items
                            if "bilibili" in (c.get("domain") or "")}
        finally:
            conn.close()

    def ensure_login(self, wait_seconds=600, on_stage=None):
        """已登录则静默复用；未登录则弹窗等待扫码，返回 Cookie 头。"""
        if websocket is None:
            raise RuntimeError("缺少依赖 websocket-client，请先安装")
        if on_stage:
            on_stage("login", "检查登录态")
        self.launch(url="https://www.bilibili.com/", visible=False)
        time.sleep(4)
        jar = self.cookies()
        if jar.get("SESSDATA"):
            if on_stage:
                on_stage("login_ok", "已复用登录态")
            return "; ".join("%s=%s" % kv for kv in jar.items())

        self.launch(url="https://passport.bilibili.com/login", visible=True)
        if on_stage:
            on_stage("login", "请在弹出的 Edge 窗口中扫码登录（最长等待 10 分钟）")
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            time.sleep(2)
            jar = self.cookies()
            if jar.get("SESSDATA"):
                if on_stage:
                    on_stage("login_ok", "登录成功，开始抓取字幕")
                return "; ".join("%s=%s" % kv for kv in jar.items())
        raise RuntimeError("等待登录超时")
