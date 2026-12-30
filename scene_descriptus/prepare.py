"""Preparation pipeline: probe -> transcript -> frames -> vision/OCR -> timeline.

Runs in a worker thread; every step reports progress in plain words.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from . import media, vision
from .core import (Cue, Timeline, dedupe_cues, detect_advert_segments,
                   find_sidecar_captions, fmt_time_spoken, parse_captions)


def prepare(video_path: str, settings, progress=lambda msg: None,
            cancel=lambda: False) -> Timeline:
    video_path = str(video_path)
    progress("Probing the video file.")
    info = media.probe(video_path)
    duration = info["duration"]
    if duration <= 0:
        raise media.MediaError("That file reports zero duration. "
                               "It may not be a video file.")
    progress(f"Video is {fmt_time_spoken(duration)} long"
             + (f", titled {info['title']}" if info["title"] else "") + ".")
    tl = Timeline(title=info["title"] or Path(video_path).stem,
                  duration=duration)

    # --- transcript: sidecar captions, embedded, else faster-whisper
    transcript = []
    sidecar = find_sidecar_captions(video_path)
    if sidecar:
        progress(f"Found captions file {sidecar.name}. Reading it.")
        transcript = parse_captions(sidecar.read_text(encoding="utf-8",
                                                     errors="ignore"))
    if not transcript and info["has_subtitles"]:
        progress("Extracting embedded captions.")
        with tempfile.TemporaryDirectory() as tmp:
            sub = media.extract_embedded_subtitles(
                video_path, str(Path(tmp) / "subs.srt"))
            if sub:
                transcript = parse_captions(
                    Path(sub).read_text(encoding="utf-8", errors="ignore"))
    if not transcript:
        progress("No captions found. Trying local speech recognition.")
        try:
            transcript = vision.transcribe(video_path, progress=progress)
            progress(f"Transcript done: {len(transcript)} spoken lines.")
        except vision.VisionError as exc:
            progress(str(exc) + " Continuing with visual description only.")
    else:
        progress(f"Transcript ready: {len(transcript)} spoken lines.")
    tl.transcript = transcript

    # --- advert / sponsor segments
    tl.segments = detect_advert_segments(transcript, info["chapters"], duration)
    if tl.segments:
        progress(f"Detected {len(tl.segments)} possible advert or sponsor "
                 "segment" + ("s." if len(tl.segments) != 1 else "."))
        for seg in tl.segments:
            progress(f"  {seg.spoken()} at {seg.start:.0f} seconds.")

    # --- frames + vision + OCR
    progress("Finding scene changes.")
    cuts = media.scene_cut_times(video_path)
    times = media.sample_times(duration, cuts, settings.frame_interval)
    model = vision.check_model(settings.model, settings.ollama_url,
                               progress=progress)
    progress(f"Describing {len(times)} frames with model {model}. "
             "This runs on your laptop and can take a while; progress "
             "will be spoken for every frame.")
    cues = []
    previous = ""
    with tempfile.TemporaryDirectory(prefix="scene-descriptus-") as tmp:
        for i, at in enumerate(times, 1):
            if cancel():
                progress("Preparation cancelled. Keeping what is done so far.")
                break
            frame = str(Path(tmp) / f"frame-{i:04d}.jpg")
            try:
                media.extract_frame(video_path, at, frame)
            except media.MediaError as exc:
                progress(f"Warning: {exc}")
                continue
            ocr = vision.ocr_image(frame)
            progress(f"Describing frame {i} of {len(times)} "
                     f"at {at:.0f} seconds.")
            try:
                text = vision.describe_frame(
                    frame, model=model, base_url=settings.ollama_url,
                    context=previous, detail=settings.detail,
                    progress=progress)
            except vision.VisionError as exc:
                # Loud failure, but keep OCR/transcript value if we have any.
                if ocr:
                    cues.append(Cue(at, at + settings.frame_interval,
                                    f"On-screen text: {ocr}", "ocr"))
                tl.cues = dedupe_cues(cues)
                tl.sort()
                raise
            if ocr and ocr.lower() not in text.lower():
                text = text.rstrip(".") + f". On-screen text: {ocr}"
            cues.append(Cue(at, at + settings.frame_interval, text))
            previous = text
            if i % 5 == 0 or i == len(times):
                pct = int(100 * i / len(times))
                progress(f"Describing frame {i} of {len(times)}, "
                         f"about {pct} percent.")
    tl.cues = dedupe_cues(cues)
    tl.sort()
    progress(f"Description ready: {len(tl.cues)} description lines. "
             "Press Play, or press W any time to ask what just happened.")
    return tl
