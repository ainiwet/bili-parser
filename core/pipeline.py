# -*- coding: utf-8 -*-
"""解析流水线：链接 -> 登录态 -> 官方字幕 / 本地转写 -> 保存产物。"""
import json
import os
import re
import threading
import time
import traceback

from . import asr, bili, browser

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.environ.get("BILI_OUTPUT_DIR", r"D:\bilibili解析")
PROFILE_DIR = os.path.join(OUTPUT_DIR, ".bili_profile")
CACHE_DIR = os.path.join(PROJECT_DIR, "cache")
DEBUG_PORT = int(os.environ.get("BILI_DEBUG_PORT", "9333"))

_lock = threading.Lock()
_state = {
    "running": False,
    "stage": "idle",
    "message": "空闲",
    "error": None,
    "result": None,
    "started_at": None,
}


def state():
    with _lock:
        return dict(_state)


def result():
    with _lock:
        return _state["result"]


def _set(stage, message):
    with _lock:
        _state["stage"] = stage
        _state["message"] = message


def _fail(message):
    with _lock:
        _state["running"] = False
        _state["stage"] = "error"
        _state["message"] = message
        _state["error"] = message


def start(url):
    """启动一次解析任务，已有任务时返回 False。"""
    with _lock:
        if _state["running"]:
            return False
        _state.update(running=True, stage="start", message="任务已启动", error=None,
                      result=None, started_at=time.time())
    threading.Thread(target=_run, args=(url,), daemon=True).start()
    return True


def _safe_name(title, limit=60):
    name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", title or "未命名")
    return name[:limit].strip() or "未命名"


def _run(url):
    session = browser.EdgeSession(PROFILE_DIR, DEBUG_PORT)
    try:
        _set("resolve", "正在解析链接")
        bvid = bili.resolve_bvid(url)

        info = bili.view(bvid)
        _set("login", "准备登录态")
        cookie = session.ensure_login(on_stage=_set)

        _set("subtitle", "正在获取官方字幕")
        subtitles = bili.subtitles(bvid, info["cid"], cookie)
        rows, source = [], ""
        if subtitles:
            preferred = next(
                (s for s in subtitles if s["lan"] in ("ai-zh", "zh-CN", "zh-Hans")),
                subtitles[0])
            rows = bili.download_subtitle(preferred["url"])
            source = "官方字幕（%s）" % (preferred["lan_doc"] or preferred["lan"])

        if not rows:
            _set("audio", "没有官方字幕，下载音频准备转写")
            os.makedirs(CACHE_DIR, exist_ok=True)
            audio_path = os.path.join(CACHE_DIR, bvid + ".m4s")
            if not (os.path.exists(audio_path) and os.path.getsize(audio_path) > 0):
                urls = bili.audio_urls(bvid, info["cid"])
                last_err = None
                for url in urls:
                    for _ in range(2):
                        try:
                            _set("audio", "正在下载音频（%d 个备用源）" % len(urls))
                            bili.download(url, audio_path)
                            last_err = None
                            break
                        except Exception as exc:  # 换备用 CDN 重试
                            last_err = exc
                    if last_err is None:
                        break
                if last_err is not None:
                    raise RuntimeError("下载音频失败：%s" % last_err)
            _set("asr", "本地语音识别中，请稍候…")
            stop = threading.Event()
            began = time.time()

            def _tick():
                while not stop.wait(5):
                    used = int(time.time() - began)
                    _set("asr", "本地语音识别中（已用 %d 分 %d 秒）" % (used // 60, used % 60))

            threading.Thread(target=_tick, daemon=True).start()
            try:
                rows, _ = asr.transcribe(audio_path, model_dir=os.path.join(CACHE_DIR, "models"))
            finally:
                stop.set()
            source = "本地语音识别（faster-whisper small）"
            try:
                os.remove(audio_path)
            except OSError:
                pass

        if not rows:
            raise RuntimeError("没有获得任何字幕或转写内容")

        _set("save", "正在保存产物")
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        base = _safe_name(info["title"])
        txt_path = os.path.join(OUTPUT_DIR, base + "_字幕.txt")
        lines = [{"t": bili.format_ts(ts), "text": text} for ts, text in rows]
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write("\n".join("[%s] %s" % (x["t"], x["text"]) for x in lines))

        meta = {
            "video": info,
            "source": source,
            "segments": len(lines),
            "chars": sum(len(x["text"]) for x in lines),
            "subtitle_path": txt_path,
            "parsed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        meta_path = os.path.join(OUTPUT_DIR, base + "_元信息.json")
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)

        payload = dict(meta)
        payload["lines"] = lines
        with _lock:
            _state.update(running=False, stage="done", message="解析完成",
                          result=payload, error=None)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        _fail(str(exc))
    finally:
        session.close()
