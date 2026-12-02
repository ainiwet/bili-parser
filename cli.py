# -*- coding: utf-8 -*-
"""命令行入口：解析 B 站视频，可选生成四段式总结。

用法：
    python cli.py "<链接或BV号>" [--summary] [--output 目录]
"""
import argparse
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from core import pipeline, summary  # noqa: E402


def _wait(state_fn, done_stages=("done", "error"), timeout=3600):
    last = None
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = state_fn()
        message = state.get("message") or ""
        if message != last:
            print("[%s] %s" % (state.get("stage"), message), flush=True)
            last = message
        if state.get("stage") in done_stages or (not state.get("running") and state.get("stage") != "idle"):
            return state
        time.sleep(1)
    raise RuntimeError("任务超时")


def main():
    parser = argparse.ArgumentParser(description="B 站视频解析")
    parser.add_argument("url", help="视频链接或 BV 号")
    parser.add_argument("--summary", action="store_true", help="解析后生成四段式总结")
    parser.add_argument("--output", help="产物输出目录，默认 D:\\bilibili解析")
    args = parser.parse_args()

    if args.output:
        pipeline.OUTPUT_DIR = os.path.abspath(args.output)

    if not pipeline.start(args.url):
        print("已有任务在运行，请稍后再试", file=sys.stderr)
        return 2
    state = _wait(pipeline.state)
    if state.get("stage") == "error":
        print("解析失败：%s" % state.get("error"), file=sys.stderr)
        return 1

    result = pipeline.result() or {}
    payload = {
        "title": (result.get("video") or {}).get("title"),
        "owner": (result.get("video") or {}).get("owner"),
        "source": result.get("source"),
        "segments": result.get("segments"),
        "chars": result.get("chars"),
        "subtitle_path": result.get("subtitle_path"),
        "summary_path": None,
    }

    if args.summary:
        ok, message = summary.start()
        if not ok:
            print("总结启动失败：%s" % message, file=sys.stderr)
            return 1
        state = _wait(summary.state)
        if state.get("stage") == "error":
            print("总结失败：%s" % state.get("error"), file=sys.stderr)
            return 1
        payload["summary_path"] = state.get("path")

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
