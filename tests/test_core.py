import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scene_descriptus import VERSION_STRING
from scene_descriptus.core import (Cue, Settings, Timeline, dedupe_cues,
                                   detect_advert_segments, export_json,
                                   export_srt, export_text, export_vtt,
                                   fmt_time, parse_captions)
from scene_descriptus.demo import demo_timeline
from scene_descriptus.diagnostics import recommend
from scene_descriptus.media import sample_times


def test_version_string():
    assert VERSION_STRING == "Scene Descriptus, version 2027.0.2, build 366"


def test_fmt_time():
    assert fmt_time(0) == "0:00"
    assert fmt_time(65) == "1:05"
    assert fmt_time(3661) == "1:01:01"


def test_parse_srt_and_vtt():
    srt = ("1\n00:00:01,000 --> 00:00:03,500\nHello <b>there</b>.\n\n"
           "2\n00:01:04,000 --> 00:01:06,000\nSecond line.\n")
    cues = parse_captions(srt)
    assert len(cues) == 2
    assert cues[0].start == 1.0 and cues[0].text == "Hello there."
    assert cues[1].start == 64.0
    vtt = "WEBVTT\n\n00:02.500 --> 00:05.000\nWebVTT line.\n"
    cues = parse_captions(vtt)
    assert len(cues) == 1 and cues[0].start == 2.5


def test_advert_detection_transcript_and_chapters():
    transcript = [
        Cue(10, 14, "Welcome back everyone.", "transcript"),
        Cue(60, 66, "This video is sponsored by SilkShine, use code X.",
            "transcript"),
        Cue(300, 305, "Smash that like button!", "transcript"),
    ]
    segs = detect_advert_segments(
        transcript,
        chapters=[{"start": 500, "end": 545, "title": "Sponsor break"}],
        duration=900)
    cats = [s.category for s in segs]
    assert "sponsor" in cats and "interaction" in cats
    sponsor = [s for s in segs if s.start == 60][0]
    assert sponsor.end > sponsor.start
    chapter_seg = [s for s in segs if s.source == "chapter"][0]
    assert chapter_seg.confidence >= 0.9
    assert "sponsor segment" in chapter_seg.spoken()


def test_timeline_what_just_happened_and_segment_at():
    tl = demo_timeline()
    text = tl.what_just_happened(35)
    assert "scissors" in text or "eyebrow" in text
    seg = tl.segment_at(60)
    assert seg is not None and seg.category == "sponsor"
    assert tl.segment_at(10) is None
    assert tl.cue_at_or_before(15).start == 14


def test_dedupe():
    cues = [Cue(0, 4, "A woman stands in a kitchen."),
            Cue(5, 9, "A woman stands in a kitchen"),
            Cue(30, 34, "A dog runs across the garden.")]
    out = dedupe_cues(cues)
    assert len(out) == 2


def test_exports():
    tl = demo_timeline()
    srt = export_srt(tl)
    assert "00:00:02,000 -->" in srt and "presenter" in srt
    vtt = export_vtt(tl)
    assert vtt.startswith("WEBVTT") and "00:00:02.000" in vtt
    text = export_text(tl)
    assert "Description:" in text and "Segment:" in text
    data = json.loads(export_json(tl))
    assert data["duration"] == 180
    roundtrip = Timeline.from_dict(data)
    assert len(roundtrip.cues) == len(tl.cues)
    assert roundtrip.segments[0].category == "sponsor"


def test_settings_roundtrip_and_validate(tmp_path):
    path = tmp_path / "settings.json"
    s = Settings(mode="bogus", advert_action="skip_announce",
                 speech_rate=99, speech_volume=-5)
    s.save(path)
    loaded = Settings.load(path)
    assert loaded.mode == "gaps"               # invalid repaired
    assert loaded.advert_action == "skip_announce"
    assert loaded.speech_rate == 10            # clamped
    assert loaded.speech_volume == 0
    assert loaded.model == "qwen3-vl:4b"
    missing = Settings.load(tmp_path / "nope.json")
    assert missing.mode == "gaps"


def test_sample_times_merges_cuts_and_caps():
    times = sample_times(100, cuts=[10.0, 50.0], interval=10)
    assert 10.3 in times and 50.3 in times
    assert times == sorted(times)
    capped = sample_times(100000, cuts=[], interval=1, cap=50)
    assert len(capped) == 50


def test_recommend_tiers():
    assert "8b" in recommend(32, [("RTX", 16)])
    assert "4b" in recommend(16, [("RTX", 8)])
    assert "2b" in recommend(16, [])
    assert "Tiny" in recommend(8, [])
