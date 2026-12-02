# -*- coding: utf-8 -*-
"""在线大模型调用（OpenAI 兼容接口，支持 DeepSeek / 通义 / Moonshot / OpenAI 等）。"""
import json
import os
import urllib.error
import urllib.request

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DEFAULT = {
    "base": "https://api.deepseek.com",
    "key": "",
    "model": "deepseek-chat",
}


def load_config():
    cfg = dict(DEFAULT)
    path = os.path.join(PROJECT_DIR, "config.json")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    cfg["base"] = os.environ.get("BILI_LLM_BASE", cfg.get("base", ""))
    cfg["key"] = os.environ.get("BILI_LLM_KEY", cfg.get("key", ""))
    cfg["model"] = os.environ.get("BILI_LLM_MODEL", cfg.get("model", ""))
    return cfg


def chat(messages, temperature=0.3, timeout=240):
    cfg = load_config()
    if not cfg.get("key"):
        raise RuntimeError("未配置大模型 API Key，请在 config.json 中填写 key")
    base = (cfg["base"] or "").rstrip("/")
    url = base + ("/chat/completions" if base.endswith("/v1") else "/v1/chat/completions")
    payload = json.dumps({
        "model": cfg["model"],
        "messages": messages,
        "temperature": temperature,
        "stream": False,
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": "Bearer " + cfg["key"],
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")[:300]
        raise RuntimeError("大模型接口返回 %s：%s" % (exc.code, detail))
    try:
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        raise RuntimeError("大模型返回格式异常：%s" % str(data)[:200])
