# -*- coding: utf-8 -*-
"""四段式总结：基于字幕调用在线大模型，产出结构化 Markdown。"""
import os
import re
import threading

from . import llm, pipeline

_lock = threading.Lock()
_state = {
    "running": False,
    "stage": "idle",
    "message": "",
    "error": None,
    "markdown": "",
    "path": "",
}

PROMPT = """你是严谨的内容转述者。请只依据下面的视频字幕作答，不得编造字幕中没有的内容。

视频标题：{title}
UP 主：{owner}
视频时长：{duration} 秒

输出要求（严格遵守）：
1. 第一段《第三人称转述》：严格控制在 180～220 字（含标点），超过 220 字必须删减；主语一律用“UP 主”，禁止使用“视频提出/本视频”等说法，只做客观转述。
2. 第二段《重点与执行步骤》：每个重点配一条步骤，一一对应；每条步骤后必须附“理由”，理由严格转述 UP 主的原意。
3. 第三段《反面对照中值得学习的句子》：只收录 UP 主用来否定错误做法、强调正确做法的原话（如“这个不叫放松，这个叫浪费时间”），不要收录普通陈述句。
4. 第四段《值得思考的点》：提出可讨论的疑问或值得进一步验证的问题，不要复述视频观点；条数按视频长度调整，最多 10 条。
前三段不得掺杂任何主观感受、评价或建议；括号只用于标注“原话/理由”等说明。
只输出 Markdown，不要输出额外解释。

字幕全文：
{transcript}"""


def state():
    with _lock:
        return dict(_state)


def _set(**kw):
    with _lock:
        _state.update(kw)


def start():
    """基于最近一次解析结果生成总结。"""
    result = pipeline.result()
    if not result:
        return False, "还没有解析结果，请先解析视频"
    with _lock:
        if _state["running"]:
            return False, "总结正在生成中"
        _state.update(running=True, stage="running", message="正在生成总结", error=None,
                      markdown="", path="")
    threading.Thread(target=_run, args=(result,), daemon=True).start()
    return True, ""


def _enforce_first_section(text, limit=220):
    """第一段超过字数上限时反复压缩；仍超标则按句号截断兜底。"""
    def locate(doc):
        lines = doc.split("\n")
        start = next((i for i, line in enumerate(lines) if line.strip().startswith("#")), None)
        if start is None:
            return None
        end = next((i for i in range(start + 1, len(lines)) if lines[i].strip().startswith("#")), len(lines))
        return lines, start, end, "\n".join(lines[start + 1:end]).strip()

    for _ in range(3):
        found = locate(text)
        if not found:
            return text
        lines, start, end, body = found
        if len(body.replace("\n", "").strip()) <= limit:
            return text
        try:
            short = llm.chat([
                {"role": "system", "content": "你是严谨的编辑，只做压缩，不添加任何新信息。"},
                {"role": "user", "content": "当前文字约 %d 字，请压缩到 180～210 字（含标点），"
                                            "保持第三人称、主语为“UP 主”，保留关键信息，"
                                            "只输出压缩后的段落：\n\n%s" % (len(body), body)},
            ], temperature=0.2).strip()
        except Exception:
            break
        if not short:
            break
        text = "\n".join(lines[:start + 1] + ["", short] + lines[end:])

    found = locate(text)
    if not found:
        return text
    lines, start, end, body = found
    clean = body.replace("\n", "").strip()
    if len(clean) <= limit:
        return text
    cut = clean[:limit]
    pos = max(cut.rfind("。"), cut.rfind("；"), cut.rfind("！"), cut.rfind("？"))
    shortened = cut[:pos + 1] if pos > 100 else cut
    return "\n".join(lines[:start + 1] + ["", shortened] + lines[end:])


def _run(result):
    try:
        video = result.get("video") or {}
        transcript = "\n".join("[%s] %s" % (x["t"], x["text"]) for x in result.get("lines") or [])
        if len(transcript) > 24000:
            transcript = transcript[:24000]
        prompt = PROMPT.format(
            title=video.get("title", ""), owner=video.get("owner", ""),
            duration=video.get("duration", 0), transcript=transcript)
        text = llm.chat([
            {"role": "system", "content": "你是一名严谨、克制的内容转述者，严格按用户给定的格式输出。"},
            {"role": "user", "content": prompt},
        ])
        text = _enforce_first_section(text)
        _set(stage="save", message="正在保存总结")
        os.makedirs(pipeline.OUTPUT_DIR, exist_ok=True)
        name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", video.get("title") or "未命名")[:60]
        path = os.path.join(pipeline.OUTPUT_DIR, name + "_总结.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        _set(running=False, stage="done", message="总结完成", markdown=text, path=path)
    except Exception as exc:  # noqa: BLE001
        _set(running=False, stage="error", message=str(exc), error=str(exc))
