# -*- coding: utf-8 -*-
"""本地语音识别兜底：faster-whisper（CPU/int8，中文）。"""
import os


def transcribe(audio_path, model_size="small", model_dir=None):
    """返回 [(秒, 文本)] 与音频时长。"""
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
    from faster_whisper import WhisperModel

    root = model_dir or os.path.join(os.getcwd(), "models")
    local = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models", model_size)
    if os.path.isfile(os.path.join(local, "model.bin")):
        model = WhisperModel(local, device="cpu", compute_type="int8")
    else:
        os.makedirs(root, exist_ok=True)
        model = WhisperModel(model_size, device="cpu", compute_type="int8", download_root=root)
    segments, info = model.transcribe(
        audio_path,
        language="zh",
        beam_size=5,
        condition_on_previous_text=False,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500),
    )
    rows = [(float(s.start), s.text.strip()) for s in segments if s.text.strip()]
    return rows, float(getattr(info, "duration", 0) or 0)
