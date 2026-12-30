"""'Check my laptop' diagnostics, written as spoken-friendly plain text."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from . import VERSION_STRING
from .vision import DEFAULT_MODEL, loaded_models, ollama_models, resolve_model


def _ram_gb():
    try:
        if sys.platform.startswith("win"):
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory"],
                capture_output=True, text=True, timeout=30)
            return int(out.stdout.strip()) / 1e9
        if hasattr(os, "sysconf"):
            return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 1e9
    except Exception:
        pass
    return None


def _gpus():
    gpus = []
    try:
        if sys.platform.startswith("win"):
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_VideoController | "
                 "ForEach-Object { \"$($_.Name)|$($_.AdapterRAM)\" }"],
                capture_output=True, text=True, timeout=30)
            for line in out.stdout.splitlines():
                if "|" in line:
                    name, ram = line.rsplit("|", 1)
                    try:
                        gb = int(ram) / 1e9
                    except ValueError:
                        gb = 0
                    gpus.append((name.strip(), gb))
        exe = shutil.which("nvidia-smi")
        if exe:
            out = subprocess.run(
                [exe, "--query-gpu=name,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=30)
            for line in out.stdout.splitlines():
                if "," in line:
                    name, mib = line.rsplit(",", 1)
                    gpus.append((name.strip() + " (NVIDIA)",
                                 float(mib) / 1024))
    except Exception:
        pass
    return gpus


def recommend(ram_gb, gpus) -> str:
    vram = max([g[1] for g in gpus], default=0)
    if vram >= 10:
        return ("Best local tier: qwen3-vl:8b, about 6.1 gigabytes. "
                "Richest descriptions.")
    if vram >= 5 or (ram_gb and ram_gb >= 24):
        return ("Balanced tier, recommended start: qwen3-vl:4b, about "
                "3.3 gigabytes.")
    if vram >= 3 or (ram_gb and ram_gb >= 14):
        return "Light tier: qwen3-vl:2b, about 1.9 gigabytes."
    return ("Tiny tier: qwen3-vl:2b on CPU will be slow; consider "
            "moondream for basic captions. Pre-processing still works, "
            "it just takes longer.")


def diagnostics_text(ollama_url: str = "http://localhost:11434",
                     model: str = DEFAULT_MODEL) -> str:
    ram = _ram_gb()
    gpus = _gpus()
    free = shutil.disk_usage(str(Path.home())).free / 1e9
    lines = [VERSION_STRING + " — laptop check", ""]
    lines.append(f"Operating system: {platform.platform()}")
    lines.append(f"Python: {platform.python_version()}")
    lines.append(f"RAM: {ram:.1f} gigabytes" if ram else "RAM: could not read")
    if gpus:
        for name, gb in gpus:
            lines.append(f"Graphics: {name}, about {gb:.1f} gigabytes")
    else:
        lines.append("Graphics: could not read a graphics card. "
                     "CPU-only description still works, more slowly.")
    lines.append(f"Free disk space: {free:.0f} gigabytes")
    for tool in ("ffmpeg", "ffprobe", "tesseract", "ollama"):
        path = shutil.which(tool)
        lines.append(f"{tool}: {'found at ' + path if path else 'NOT installed'}")
    lines.append(f"Selected vision model: {model}")
    models = ollama_models(ollama_url, timeout=20)
    if models is None:
        lines.append("Ollama: not answering. Press Set up for me "
                     "in the main window; it guides the install and "
                     "downloads the model.")
    elif models:
        lines.append("Ollama models installed: " + ", ".join(models))
        resolved = resolve_model(models, model)
        if resolved:
            lines.append(f"Selected model check: READY as {resolved}.")
        else:
            lines.append(
                f"Selected model check: NOT downloaded. {model} is "
                "not in Ollama's list above. Press Set up for me, "
                "or choose a downloaded model.")
        loaded = loaded_models(ollama_url)
        lines.append("Ollama models loaded in memory now: " +
                     (", ".join(loaded) if loaded else
                      "none yet; first description loads one and "
                      "can take a few minutes"))
    else:
        lines.append("Ollama is running but no models are downloaded "
                     "yet. Press Set up for me to download one.")
    try:
        import faster_whisper  # noqa: F401
        lines.append("faster-whisper: installed, transcription available")
    except Exception:
        lines.append("faster-whisper: not in this build (optional). "
                     "Sidecar captions still work.")
    lines += ["", "Recommendation: " + recommend(ram, gpus)]
    return "\n".join(lines) + "\n"
