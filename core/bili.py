# -*- coding: utf-8 -*-
"""B 站接口封装：链接解析、视频信息、wbi 签名、官方字幕、音频流。"""
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import time
import urllib.parse
import urllib.request

# 只走 IPv4：部分网络到 B 站/CDN 的 IPv6 路由不通，会卡在 TLS 握手
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(*args, **kwargs):
    return [info for info in _orig_getaddrinfo(*args, **kwargs) if info[0] == socket.AF_INET]


socket.getaddrinfo = _ipv4_getaddrinfo

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
BASE_HEADERS = {
    "User-Agent": UA,
    "Referer": "https://www.bilibili.com/",
    "Origin": "https://www.bilibili.com",
}

# wbi 混淆表
_MIXIN = [46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
          33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
          61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62,
          11, 36, 20, 34, 44, 52]

_wbi_cache = {"key": "", "ts": 0.0}


def _fetch_curl(url, headers=None, timeout=30):
    """urllib 被重置时用系统 curl 兜底（Windows 自带 curl）。"""
    curl = shutil.which("curl") or r"C:\Windows\System32\curl.exe"
    if not curl or not os.path.isfile(curl):
        raise RuntimeError("curl 不可用")
    hdrs = headers or BASE_HEADERS
    cmd = [curl, "-s", "--ssl-no-revoke", "--max-time", str(timeout),
           "-A", hdrs.get("User-Agent", UA),
           "-e", hdrs.get("Referer", "https://www.bilibili.com/")]
    if hdrs.get("Cookie"):
        cmd += ["-H", "Cookie: " + hdrs["Cookie"]]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, timeout=timeout + 5)
    if out.returncode != 0 or not out.stdout:
        raise RuntimeError("curl 请求失败: " + out.stderr.decode("utf-8", "ignore")[:120])
    return out.stdout


def _fetch(url, headers=None, timeout=30):
    try:
        req = urllib.request.Request(url, headers=headers or BASE_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception:
        return _fetch_curl(url, headers, timeout)


def get_json(url, headers=None, timeout=30, retries=3):
    last = None
    for attempt in range(retries):
        try:
            return json.loads(_fetch(url, headers, timeout).decode("utf-8"))
        except Exception as exc:  # 连接被重置/超时时退避重试
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise last


def resolve_bvid(text):
    """从链接或文本里提取 BV 号，支持 b23.tv 短链重定向。"""
    text = (text or "").strip()
    m = re.search(r"BV[0-9A-Za-z]{10}", text)
    if m:
        return m.group(0)
    m = re.search(r"https?://\S+", text)
    if not m:
        raise ValueError("没有识别到 B 站链接或 BV 号")
    url = m.group(0)
    req = urllib.request.Request(url, headers=BASE_HEADERS)
    with urllib.request.urlopen(req, timeout=20) as resp:
        final = resp.geturl()
    m = re.search(r"BV[0-9A-Za-z]{10}", final)
    if not m:
        raise ValueError("短链跳转后仍未找到 BV 号")
    return m.group(0)


def view(bvid):
    """视频基本信息。"""
    data = get_json("https://api.bilibili.com/x/web-interface/view?bvid=" + bvid)
    if data.get("code") != 0:
        raise RuntimeError("获取视频信息失败：%s" % data.get("message"))
    d = data["data"]
    page = (d.get("pages") or [{}])[0]
    return {
        "bvid": d["bvid"],
        "aid": d["aid"],
        "cid": page.get("cid"),
        "title": d.get("title"),
        "owner": (d.get("owner") or {}).get("name"),
        "duration": d.get("duration"),
        "pubdate": d.get("pubdate"),
        "desc": d.get("desc"),
        "view": (d.get("stat") or {}).get("view"),
        "like": (d.get("stat") or {}).get("like"),
        "pages": [{"cid": p.get("cid"), "part": p.get("part"), "duration": p.get("duration")}
                  for p in (d.get("pages") or [])],
    }


def _wbi_key():
    """获取 wbi mixin key，缓存 10 分钟。"""
    now = time.time()
    if _wbi_cache["key"] and now - _wbi_cache["ts"] < 600:
        return _wbi_cache["key"]
    nav = get_json("https://api.bilibili.com/x/web-interface/nav")
    wbi = nav["data"]["wbi_img"]
    img = wbi["img_url"].rsplit("/", 1)[-1].split(".")[0]
    sub = wbi["sub_url"].rsplit("/", 1)[-1].split(".")[0]
    raw = img + sub
    key = "".join(raw[i] for i in _MIXIN)[:32]
    _wbi_cache.update(key=key, ts=now)
    return key


def sign(params):
    """wbi 签名，返回带 w_rid/wts 的查询串。"""
    p = dict(params)
    p["wts"] = int(time.time())
    items = sorted(p.items())
    query = urllib.parse.urlencode(
        [(k, "".join(ch for ch in str(v) if ch not in "!'()*")) for k, v in items])
    p["w_rid"] = hashlib.md5((query + _wbi_key()).encode("utf-8")).hexdigest()
    return urllib.parse.urlencode(p)


def subtitles(bvid, cid, cookie_header=""):
    """官方字幕列表（AI 字幕需要登录）。"""
    qs = sign({"bvid": bvid, "cid": cid})
    headers = dict(BASE_HEADERS)
    if cookie_header:
        headers["Cookie"] = cookie_header
    data = get_json("https://api.bilibili.com/x/player/wbi/v2?" + qs, headers)
    if data.get("code") != 0:
        raise RuntimeError("获取字幕列表失败：%s" % data.get("message"))
    sub = (data.get("data") or {}).get("subtitle") or {}
    result = []
    for item in sub.get("subtitles") or []:
        url = item.get("subtitle_url") or ""
        if url.startswith("//"):
            url = "https:" + url
        result.append({
            "lan": item.get("lan"),
            "lan_doc": item.get("lan_doc"),
            "url": url,
            "ai": str(item.get("lan", "")).startswith("ai"),
        })
    return result


def download_subtitle(url):
    """下载字幕 JSON 并转成 [(秒, 文本)]。"""
    data = get_json(url)
    body = data.get("body") or []
    return [(float(x.get("from", 0)), (x.get("content") or "").replace("\n", " ").strip())
            for x in body if (x.get("content") or "").strip()]


def audio_urls(bvid, cid):
    """取最高码率音频流地址列表（主地址 + 备用 CDN）。"""
    qs = sign({"bvid": bvid, "cid": cid, "fnval": 4048, "fnver": 0, "fourk": 1})
    data = get_json("https://api.bilibili.com/x/player/wbi/playurl?" + qs)
    if data.get("code") != 0:
        raise RuntimeError("获取音频流失败：%s" % data.get("message"))
    audios = ((data.get("data") or {}).get("dash") or {}).get("audio") or []
    if not audios:
        raise RuntimeError("该视频没有可用的音频流")
    best = max(audios, key=lambda a: a.get("id", 0))
    urls = [best.get("baseUrl") or best.get("base_url")]
    urls += best.get("backupUrl") or best.get("backup_url") or []
    return [u for u in urls if u]


def audio_url(bvid, cid):
    """取最高码率音频流地址（主地址）。"""
    return audio_urls(bvid, cid)[0]


def download(url, dest, referer="https://www.bilibili.com/"):
    """流式下载到本地文件。"""
    headers = {"User-Agent": UA, "Referer": referer}
    req = urllib.request.Request(url, headers=headers)
    total = 0
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as f:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    return total


def format_ts(seconds):
    seconds = int(seconds)
    return "%02d:%02d" % (seconds // 60, seconds % 60)
