"""ffprobe / ffmpeg helpers: probe, chapters, scene cuts, frame extraction."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path


class MediaError(RuntimeError):
    pass


def find_tool(name: str):
    return shutil.which(name)


def require_ffmpeg():
    missing = [t for t in ("ffmpeg", "ffprobe") if not shutil.which(t)]
    if missing:
        raise MediaError(
            "I cannot find " + " and ".join(missing) + " on this computer. "
            "Scene Descriptus needs ffmpeg to look at video frames. "
            "Install it from https://www.gyan.dev/ffmpeg/builds/ or with "
            "winget install Gyan.FFmpeg, then restart Scene Descriptus.")
    return shutil.which("ffmpeg"), shutil.which("ffprobe")


def probe(video_path: str) -> dict:
    _, ffprobe = require_ffmpeg()
    cmd = [ffprobe, "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", "-show_chapters", str(video_path)]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except Exception as exc:
        raise MediaError(f"ffprobe could not run: {exc}") from exc
    if out.returncode != 0:
        raise MediaError(
            "ffprobe could not read that file. It may be damaged or an "
            f"unsupported format. ffprobe said: {out.stderr.strip()[:300]}")
    data = json.loads(out.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    chapters = []
    for ch in data.get("chapters", []):
        chapters.append({
            "start": float(ch.get("start_time", 0)),
            "end": float(ch.get("end_time", 0)),
            "title": (ch.get("tags") or {}).get("title", ""),
        })
    return {
        "duration": float(fmt.get("duration", 0) or 0),
        "title": (fmt.get("tags") or {}).get("title", ""),
        "chapters": chapters,
        "has_subtitles": any(s.get("codec_type") == "subtitle" for s in streams),
        "video_codec": next((s.get("codec_name", "") for s in streams
                             if s.get("codec_type") == "video"), ""),
        "audio_codec": next((s.get("codec_name", "") for s in streams
                             if s.get("codec_type") == "audio"), ""),
    }


def scene_cut_times(video_path: str, threshold: float = 0.3, limit: int = 400):
    """Return scene-cut timestamps using ffprobe's scene detection."""
    _, ffprobe = require_ffmpeg()
    # Escape the path for the lavfi movie source.
    escaped = str(video_path).replace("\\", "/").replace(":", "\\:")
    cmd = [ffprobe, "-hide_banner", "-f", "lavfi",
           f"movie='{escaped}',select='gt(scene,{threshold})'",
           "-show_entries", "frame=pts_time", "-of", "csv"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    except Exception:
        return []
    times = []
    for line in out.stdout.splitlines():
        parts = line.strip().split(",")
        if len(parts) >= 2:
            try:
                times.append(float(parts[1]))
            except ValueError:
                pass
    return sorted(set(times))[:limit]


def sample_times(duration: float, cuts, interval: float = 4.0, cap: int = 300):
    """Merge scene cuts with regular sampling; cap total frames."""
    times = {0.5}
    t = interval
    while t < duration:
        times.add(round(t, 2))
        t += interval
    for c in cuts or []:
        if 0 < c < duration:
            times.add(round(c + 0.3, 2))
    ordered = sorted(times)
    if len(ordered) > cap:  # thin evenly, keep first/last
        step = len(ordered) / cap
        ordered = [ordered[int(i * step)] for i in range(cap)]
    return ordered


def extract_frame(video_path: str, at_seconds: float, out_path: str,
                  width: int = 768) -> str:
    ffmpeg, _ = require_ffmpeg()
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-ss", f"{at_seconds:.2f}", "-i", str(video_path),
           "-frames:v", "1", "-vf", f"scale={width}:-2", str(out_path)]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if out.returncode != 0 or not Path(out_path).exists():
        raise MediaError(
            f"Could not extract a frame at {at_seconds:.0f} seconds: "
            f"{out.stderr.strip()[:200]}")
    return out_path


def extract_embedded_subtitles(video_path: str, out_path: str):
    ffmpeg, _ = require_ffmpeg()
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-i", str(video_path), "-map", "0:s:0", str(out_path)]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if out.returncode == 0 and Path(out_path).exists() and Path(out_path).stat().st_size:
        return out_path
    return None
