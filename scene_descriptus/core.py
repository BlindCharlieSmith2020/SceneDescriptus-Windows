"""Core timeline, advert detection, captions, export and settings.

Pure standard library so it is fully unit-testable anywhere.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

MODES = ("gaps", "pause", "extended", "quiet")
ADVERT_ACTIONS = ("describe", "announce", "skip_announce", "skip_silent")

ADVERT_CUES = [
    (r"sponsored by", "sponsor"),
    (r"this video is sponsored", "sponsor"),
    (r"use (my |the )?code\b", "sponsor"),
    (r"link in the description", "sponsor"),
    (r"thanks to .{0,40} for sponsoring", "sponsor"),
    (r"check out .{0,40} at the link", "sponsor"),
    (r"subscribe to (my|the) channel", "selfpromo"),
    (r"hit the (like|subscribe|bell)", "interaction"),
    (r"smash that like button", "interaction"),
    (r"before we (start|begin|get into)", "intro"),
    (r"in this video (i|we)('ll| will)", "intro"),
]


def fmt_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def fmt_time_spoken(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    parts = []
    if h:
        parts.append(f"{h} hour" + ("s" if h != 1 else ""))
    if m:
        parts.append(f"{m} minute" + ("s" if m != 1 else ""))
    if s or not parts:
        parts.append(f"{s} second" + ("s" if s != 1 else ""))
    return ", ".join(parts)


def srt_time(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def vtt_time(seconds: float) -> str:
    return srt_time(seconds).replace(",", ".")


@dataclass
class Cue:
    start: float
    end: float
    text: str
    kind: str = "description"  # description | ocr | transcript | advert | system

    def label(self) -> str:
        return f"[{fmt_time(self.start)}] {self.text}"


@dataclass
class Segment:
    start: float
    end: float
    category: str = "sponsor"
    confidence: float = 0.6
    source: str = "transcript"
    label: str = ""

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def spoken(self) -> str:
        name = {
            "sponsor": "sponsor segment",
            "selfpromo": "self-promotion segment",
            "interaction": "subscribe reminder",
            "intro": "intro segment",
            "advert": "advert",
        }.get(self.category, self.category)
        conf = "Likely " if self.confidence < 0.85 else ""
        return f"{conf}{name}, {fmt_time_spoken(self.duration)}"


@dataclass
class Timeline:
    cues: list = field(default_factory=list)        # list[Cue]
    segments: list = field(default_factory=list)    # list[Segment]
    transcript: list = field(default_factory=list)  # list[Cue]
    duration: float = 0.0
    title: str = ""

    def sort(self) -> None:
        self.cues.sort(key=lambda c: (c.start, c.end))
        self.segments.sort(key=lambda s: s.start)
        self.transcript.sort(key=lambda c: c.start)

    def cues_between(self, start: float, end: float):
        return [c for c in self.cues if start <= c.start < end]

    def cue_at_or_before(self, t: float):
        best = None
        for c in self.cues:
            if c.start <= t:
                best = c
            else:
                break
        return best

    def what_just_happened(self, t: float, window: float = 30.0) -> str:
        recent = [c for c in self.cues if t - window <= c.start <= t]
        spoken = [c for c in self.transcript if t - window <= c.start <= t]
        parts = []
        if recent:
            parts.append(" ".join(c.text for c in recent[-3:]))
        if spoken:
            parts.append("Just said: " + " ".join(c.text for c in spoken[-3:]))
        if not parts:
            return "Nothing described yet in the last half minute."
        return " ".join(parts)

    def segment_at(self, t: float):
        for s in self.segments:
            if s.start <= t < s.end:
                return s
        return None

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "duration": self.duration,
            "cues": [asdict(c) for c in self.cues],
            "segments": [asdict(s) for s in self.segments],
            "transcript": [asdict(c) for c in self.transcript],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Timeline":
        tl = cls(title=data.get("title", ""), duration=float(data.get("duration", 0)))
        tl.cues = [Cue(**c) for c in data.get("cues", [])]
        tl.segments = [Segment(**s) for s in data.get("segments", [])]
        tl.transcript = [Cue(**c) for c in data.get("transcript", [])]
        tl.sort()
        return tl


def dedupe_cues(cues):
    """Drop near-duplicate consecutive descriptions."""
    out = []
    for c in sorted(cues, key=lambda x: x.start):
        text = " ".join(c.text.split())
        if not text:
            continue
        if out and _similar(out[-1].text, text) and c.start - out[-1].start < 20:
            continue
        out.append(Cue(c.start, c.end, text, c.kind))
    return out


def _similar(a: str, b: str) -> bool:
    aw = set(re.findall(r"[a-z0-9']+", a.lower()))
    bw = set(re.findall(r"[a-z0-9']+", b.lower()))
    if not aw or not bw:
        return a.strip().lower() == b.strip().lower()
    return len(aw & bw) / max(len(aw), len(bw)) >= 0.8


# ---------------------------------------------------------------- captions

_TS = re.compile(
    r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{1,3})"
)
_TS_SHORT = re.compile(r"(\d+):(\d{2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{2})[,.](\d{1,3})")


def _ts_to_sec(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def parse_captions(text: str):
    """Parse SRT or WebVTT text into transcript Cues."""
    cues = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n"))
    for block in blocks:
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        start = end = None
        body = []
        for ln in lines:
            m = _TS.search(ln)
            if m:
                start = _ts_to_sec(*m.groups()[:4])
                end = _ts_to_sec(*m.groups()[4:])
                continue
            m2 = _TS_SHORT.search(ln)
            if m2:
                g = m2.groups()
                start = _ts_to_sec(0, g[0], g[1], g[2])
                end = _ts_to_sec(0, g[3], g[4], g[5])
                continue
            if ln == "WEBVTT" or ln.upper().startswith(
                    ("NOTE ", "STYLE", "REGION")):
                continue
            if re.fullmatch(r"\d+", ln):
                continue
            body.append(re.sub(r"<[^>]+>", "", ln))
        if start is not None and body:
            cues.append(Cue(start, end or start + 2, " ".join(body), "transcript"))
    cues.sort(key=lambda c: c.start)
    return cues


def find_sidecar_captions(video_path: str):
    p = Path(video_path)
    for ext in (".srt", ".vtt"):
        cand = p.with_suffix(ext)
        if cand.exists():
            return cand
        for cand in p.parent.glob(p.stem + ".*" + ext):
            return cand
    return None


# ---------------------------------------------------------------- adverts

def detect_advert_segments(transcript, chapters=None, duration=0.0):
    """Heuristic advert/sponsor detection from chapters + transcript cues."""
    segments = []
    for ch in chapters or []:
        title = (ch.get("title") or "").lower()
        if any(k in title for k in ("sponsor", "advert", "ad break", "promo")):
            segments.append(Segment(
                float(ch.get("start", 0)), float(ch.get("end", 0)),
                "sponsor", 0.95, "chapter", ch.get("title", "")))
    for cue in transcript or []:
        low = cue.text.lower()
        for pattern, category in ADVERT_CUES:
            if re.search(pattern, low):
                end = cue.end + (45 if category == "sponsor" else 10)
                if duration:
                    end = min(end, duration)
                segments.append(Segment(cue.start, max(end, cue.end),
                                        category, 0.65, "transcript", cue.text[:80]))
                break
    return merge_segments(segments)


def merge_segments(segments):
    if not segments:
        return []
    segs = sorted(segments, key=lambda s: s.start)
    merged = [segs[0]]
    for s in segs[1:]:
        last = merged[-1]
        if s.start <= last.end + 2 and s.category == last.category:
            last.end = max(last.end, s.end)
            last.confidence = max(last.confidence, s.confidence)
        else:
            merged.append(s)
    return merged


# ---------------------------------------------------------------- export

def export_srt(timeline: Timeline) -> str:
    lines = []
    for i, c in enumerate(timeline.cues, 1):
        end = max(c.end, c.start + 1.0)
        lines += [str(i), f"{srt_time(c.start)} --> {srt_time(end)}", c.text, ""]
    return "\n".join(lines)


def export_vtt(timeline: Timeline) -> str:
    lines = ["WEBVTT", ""]
    for c in timeline.cues:
        end = max(c.end, c.start + 1.0)
        lines += [f"{vtt_time(c.start)} --> {vtt_time(end)}", c.text, ""]
    return "\n".join(lines)


def export_text(timeline: Timeline) -> str:
    lines = [timeline.title or "Scene Descriptus description", ""]
    events = [(c.start, "Description", c.text) for c in timeline.cues]
    events += [(c.start, "Spoken", c.text) for c in timeline.transcript]
    events += [(s.start, "Segment", s.spoken()) for s in timeline.segments]
    for start, kind, text in sorted(events):
        lines.append(f"[{fmt_time(start)}] {kind}: {text}")
    return "\n".join(lines) + "\n"


def export_json(timeline: Timeline) -> str:
    return json.dumps(timeline.to_dict(), indent=2, ensure_ascii=False)


EXPORTERS = {"srt": export_srt, "vtt": export_vtt, "txt": export_text,
             "json": export_json}


# ---------------------------------------------------------------- settings

@dataclass
class Settings:
    mode: str = "gaps"
    advert_action: str = "announce"
    model: str = "qwen3-vl:4b"
    ollama_url: str = "http://localhost:11434"
    voice_name: str = ""
    speech_rate: int = 0          # -10..10, 0 = voice default
    speech_volume: int = 100      # 0..100
    frame_interval: float = 4.0   # seconds between sampled frames
    detail: str = "standard"      # brief | standard | extended
    last_folder: str = ""

    def validate(self) -> "Settings":
        if self.mode not in MODES:
            self.mode = "gaps"
        if self.advert_action not in ADVERT_ACTIONS:
            self.advert_action = "announce"
        self.speech_rate = max(-10, min(10, int(self.speech_rate)))
        self.speech_volume = max(0, min(100, int(self.speech_volume)))
        self.frame_interval = max(1.0, min(30.0, float(self.frame_interval)))
        return self

    @classmethod
    def load(cls, path=None) -> "Settings":
        path = Path(path) if path else default_settings_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
            return cls(**known).validate()
        except Exception:
            return cls()

    def save(self, path=None) -> Path:
        path = Path(path) if path else default_settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self.validate()), indent=2),
                        encoding="utf-8")
        return path


def default_settings_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".config")
    return Path(base) / "SceneDescriptus" / "settings.json"
