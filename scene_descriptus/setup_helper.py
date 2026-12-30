"""In-app setup: no command prompt, ever.

Checks what Scene Descriptus needs, opens the right download page for
anything missing, and downloads the vision model through Ollama's own
HTTP API with spoken progress.
"""
from __future__ import annotations

import json
import shutil
import urllib.error
import urllib.request
import webbrowser

from .vision import DEFAULT_MODEL, ollama_models, resolve_model

OLLAMA_DOWNLOAD = "https://ollama.com/download/windows"
FFMPEG_DOWNLOAD = "https://www.gyan.dev/ffmpeg/builds/"

MODEL_SIZES = {
    "qwen3-vl:4b": "about 3.3 gigabytes",
    "qwen3-vl:2b": "about 1.9 gigabytes",
    "qwen3-vl:8b": "about 6.1 gigabytes",
}


def model_size_text(model: str) -> str:
    return MODEL_SIZES.get(model, "a few gigabytes")


def setup_state(model: str = DEFAULT_MODEL,
                base_url: str = "http://localhost:11434") -> dict:
    """What is ready and what is missing, in plain terms."""
    models = ollama_models(base_url, timeout=20)
    return {
        "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
        "ollama_running": models is not None,
        "ollama_installed": bool(shutil.which("ollama")),
        "model_ready": resolve_model(models, model) is not None,
        "resolved_model": resolve_model(models, model),
        "models": models or [],
    }


def setup_summary(state: dict, model: str = DEFAULT_MODEL) -> str:
    if state["ffmpeg"] and state["model_ready"]:
        return ("All set. FFmpeg is ready and the description model "
                f"{model} is downloaded. Open a video and press "
                "Prepare description.")
    bits = []
    if not state["ffmpeg"]:
        bits.append("FFmpeg is missing, so I cannot read video files yet")
    if not state["ollama_running"]:
        bits.append("Ollama is not running, so I cannot download or "
                    "use the description model yet")
    elif not state["model_ready"]:
        bits.append(f"the description model {model} "
                    f"({model_size_text(model)}) is not downloaded yet")
    return "Setup needed: " + "; ".join(bits) + "."


def open_download(which: str) -> str:
    url = OLLAMA_DOWNLOAD if which == "ollama" else FFMPEG_DOWNLOAD
    webbrowser.open(url)
    return url


def parse_pull_line(line: str):
    """One streamed JSON line from Ollama /api/pull -> (percent, status).

    Percent is None when Ollama has not reported sizes yet.
    """
    try:
        data = json.loads(line)
    except Exception:
        return None, ""
    status = str(data.get("status") or "")
    total = data.get("total") or 0
    completed = data.get("completed") or 0
    if total:
        return min(100, int(completed * 100 / total)), status
    return None, status


def pull_model(model: str = DEFAULT_MODEL,
               base_url: str = "http://localhost:11434",
               progress=None, cancel=None) -> str:
    """Download a model via Ollama, reporting spoken-friendly progress.

    Raises RuntimeError with a plain-English message on failure.
    """
    payload = json.dumps({"model": model, "stream": True}).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + "/api/pull", data=payload,
        headers={"Content-Type": "application/json"})
    last_percent = -10
    last_status = ""
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            for raw in resp:
                if cancel and cancel():
                    raise RuntimeError("Model download cancelled. "
                                       "Nothing was broken; press Set up "
                                       "for me again to resume.")
                line = raw.decode("utf-8", "ignore")
                try:
                    err = json.loads(line).get("error")
                except Exception:
                    err = None
                if err:
                    raise RuntimeError(
                        f"Ollama could not download {model}: {err}. "
                        "Check the model name and your internet, "
                        "then press Set up for me again.")
                percent, status = parse_pull_line(line)
                if status and status != last_status and percent is None:
                    last_status = status
                    if progress:
                        progress(f"Downloading {model}: {status}.")
                if percent is not None and percent >= last_percent + 10:
                    last_percent = percent
                    if progress:
                        progress(f"Downloading {model}: "
                                 f"{percent} percent.")
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(
            f"The model download stopped: {exc}. Check your internet, "
            "make sure Ollama is running, then press Set up for me "
            "again. It resumes where it left off.") from exc
    installed = ollama_models(base_url, timeout=20)
    resolved = resolve_model(installed, model)
    if resolved is None:
        have = ", ".join(installed or []) or "none"
        raise RuntimeError(
            f"Download finished but Ollama does not list {model}. "
            f"Models it lists: {have}. Press Check my laptop and "
            "send Charlotte that report.")
    if progress:
        progress(f"Model {resolved} downloaded, verified in "
                 "Ollama's list, and ready.")
    return resolved
