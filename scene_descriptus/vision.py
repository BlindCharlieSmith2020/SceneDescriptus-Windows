"""Local vision (Ollama), OCR (tesseract) and transcript (faster-whisper).

Everything is optional and fails loudly with plain-English instructions.
Nothing leaves the laptop.
"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_MODEL = "qwen3-vl:4b"
MODEL_CHOICES = ["qwen3-vl:4b", "qwen3-vl:2b", "qwen3-vl:8b",
                 "qwen2.5vl:7b", "qwen2.5vl:3b", "llava:7b",
                 "moondream", "smollm2"]

OLLAMA_HELP = (
    "Ollama is not answering, so I cannot describe pictures yet. "
    "Press the Set up for me button: it opens the Ollama download "
    "page if needed and downloads the description model for you "
    "with spoken progress. No command prompt. Meanwhile you can "
    "still use Demo mode and captions."
)


class VisionError(RuntimeError):
    pass


def ollama_models(base_url: str = "http://localhost:11434", timeout: float = 5):
    """Return list of installed model names, or None if Ollama is absent."""
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/api/tags",
                                    timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [m.get("name", "") for m in data.get("models", [])]
    except Exception:
        return None


def describe_frame(image_path: str, model: str = DEFAULT_MODEL,
                   base_url: str = "http://localhost:11434",
                   context: str = "", detail: str = "standard",
                   timeout: float = 300) -> str:
    if ollama_models(base_url, timeout=5) is None:
        raise VisionError(OLLAMA_HELP)
    length = {"brief": "one short sentence",
              "standard": "one or two sentences",
              "extended": "two to four sentences, including clothing, "
                          "expressions, camera movement and background detail"
              }.get(detail, "one or two sentences")
    prompt = (
        "You are an audio describer for a blind viewer. Describe only what "
        f"is visible in this video frame, in {length}. Mention who is "
        "present (never name private people; say 'a man', 'a woman in a red "
        "jacket', 'the presenter'), what they are doing, expressions, the "
        "setting, and any important on-screen text quoted exactly. Do not "
        "guess what happens next. If nothing has changed, say so briefly."
    )
    if context:
        prompt += f"\nPrevious description: {context}"
    image_b64 = base64.b64encode(Path(image_path).read_bytes()).decode("ascii")
    payload = json.dumps({
        "model": model,
        "prompt": prompt,
        "images": [image_b64],
        "stream": False,
        "options": {"temperature": 0.2},
    }).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/generate", data=payload,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "ignore")[:300]
        raise VisionError(
            f"Ollama refused the request for model {model}. It may not "
            f"be downloaded yet. Press Set up for me and I will "
            f"download it. Ollama said: {body}"
        ) from exc
    except Exception as exc:
        raise VisionError(f"Ollama stopped answering: {exc}. {OLLAMA_HELP}") from exc
    text = " ".join((data.get("response") or "").split())
    if not text:
        raise VisionError("The vision model returned an empty description.")
    return text


def ocr_image(image_path: str):
    """Return OCR text via tesseract, or None if tesseract is absent."""
    exe = shutil.which("tesseract")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, str(image_path), "stdout", "--psm", "6"],
                             capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    text = " ".join(out.stdout.split())
    return text or ""


OCR_HELP = ("Tesseract OCR is not installed, so I cannot read on-screen "
            "text. Install it from https://github.com/UB-Mannheim/tesseract/wiki "
            "and restart Scene Descriptus. The vision model can still "
            "mention text it sees.")


def transcribe(video_path: str, model_size: str = "small", progress=None):
    """Transcribe with faster-whisper if installed. Returns list of Cue."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise VisionError(
            "faster-whisper is not installed, so I cannot transcribe the "
            "audio in this build. Captions from a sidecar .srt or "
            ".vtt file beside the video still work."
        ) from exc
    from .core import Cue
    if progress:
        progress("Loading the local speech-recognition model. "
                 "First time downloads it, then it works offline.")
    try:
        model = WhisperModel(model_size, device="auto", compute_type="int8")
    except Exception:
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
    segments, _info = model.transcribe(str(video_path), vad_filter=True)
    cues = []
    for seg in segments:
        text = " ".join(seg.text.split())
        if text:
            cues.append(Cue(float(seg.start), float(seg.end), text, "transcript"))
    return cues
