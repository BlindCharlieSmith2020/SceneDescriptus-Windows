"""Local vision (Ollama), OCR (tesseract) and transcript (faster-whisper).

Everything is optional and fails loudly with plain-English instructions.
Nothing leaves the laptop.
"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
import threading
import time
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


def resolve_model(installed, requested: str):
    """Match requested model to an installed Ollama name, or None.

    Ollama names vary: "moondream" is stored as "moondream:latest",
    and a pulled "qwen3-vl:4b" may appear with a longer tag. Exact
    match first, then :latest equivalence, then same base+size tag.
    """
    if not installed:
        return None
    req = (requested or "").strip()
    if req in installed:
        return req
    if req + ":latest" in installed:
        return req + ":latest"
    if req.endswith(":latest") and req[:-7] in installed:
        return req[:-7]
    for name in installed:
        if name.startswith(req + "-") or name.startswith(req + "_"):
            return name
    return None


def loaded_models(base_url: str = "http://localhost:11434",
                  timeout: float = 10):
    """Models Ollama currently has loaded in memory, or None."""
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/api/ps",
                                    timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return [m.get("name", "") for m in data.get("models", [])]
    except Exception:
        return None


def check_model(model: str = DEFAULT_MODEL,
                base_url: str = "http://localhost:11434",
                progress=None) -> str:
    """Preflight before describing: loud, specific, never silent.

    Returns the installed model name to actually use. Raises
    VisionError naming exactly what is wrong and what to press.
    A busy/loading Ollama gets a generous wait, not a 5-second
    probe that misreports it as absent.
    """
    if progress:
        progress(f"Checking Ollama and model {model}.")
    installed = ollama_models(base_url, timeout=20)
    if installed is None:
        raise VisionError(
            "Ollama did not answer within 20 seconds at "
            f"{base_url}. It may not be running, or it may be busy "
            "loading a model. Open Ollama once so it is running, "
            "wait a minute, then press Prepare description again. "
            "Or press Set up for me. " + OLLAMA_HELP)
    resolved = resolve_model(installed, model)
    if resolved is None:
        have = ", ".join(installed) if installed else "none"
        raise VisionError(
            f"The selected model {model} is not downloaded in "
            f"Ollama. Models Ollama does have: {have}. Press Set "
            "up for me and I will download the selected model, or "
            "choose one of the downloaded models in the Vision "
            "model box.")
    if progress:
        loaded = loaded_models(base_url, timeout=10) or []
        if resolve_model(loaded, resolved):
            progress(f"Model {resolved} is already loaded and ready.")
        else:
            progress(
                f"Model {resolved} is downloaded. First description "
                "loads it into memory, which can take a few minutes "
                "on some laptops. I will keep speaking while it works, "
                "so silence never means it has stopped.")
    return resolved


def describe_frame(image_path: str, model: str = DEFAULT_MODEL,
                   base_url: str = "http://localhost:11434",
                   context: str = "", detail: str = "standard",
                   timeout: float = 600, progress=None) -> str:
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
        "stream": True,
        "keep_alive": "30m",
        "options": {"temperature": 0.2},
    }).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/generate", data=payload,
        headers={"Content-Type": "application/json"})
    # Heartbeat: a loading/slow model must never sound like a hang.
    started = time.monotonic()
    done = threading.Event()
    def heartbeat():
        while not done.wait(20):
            if progress:
                elapsed = int(time.monotonic() - started)
                progress(
                    f"Still waiting for model {model}, {elapsed} "
                    "seconds so far. It is working; first frame "
                    "includes loading the model. Press P any time "
                    "for progress.")
    threading.Thread(target=heartbeat, daemon=True).start()
    parts = []
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "ignore").strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except Exception:
                    continue
                if data.get("error"):
                    raise VisionError(
                        f"Ollama reported an error for model {model}: "
                        f"{data['error']}. Press Check my laptop for "
                        "a full report, or Set up for me to download "
                        "the model again.")
                parts.append(data.get("response") or "")
                if data.get("done"):
                    break
    except VisionError:
        raise
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "ignore")[:300]
        raise VisionError(
            f"Ollama refused the request for model {model}. It may not "
            f"be downloaded yet. Press Set up for me and I will "
            f"download it. Ollama said: {body}"
        ) from exc
    except Exception as exc:
        elapsed = int(time.monotonic() - started)
        raise VisionError(
            f"Ollama stopped answering after {elapsed} seconds "
            f"while model {model} was describing: {exc}. The model "
            "may have run out of memory, or Ollama may have closed. "
            "Press Check my laptop, try the smaller qwen3-vl:2b "
            "model, then Prepare again. " + OLLAMA_HELP) from exc
    finally:
        done.set()
    text = " ".join("".join(parts).split())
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
