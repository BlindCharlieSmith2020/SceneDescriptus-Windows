"""Scene Descriptus main window — wxPython, native controls, NVDA-first.

Playback: wx.media.MediaCtrl when available (Windows Media Foundation /
DirectShow). If it cannot load the file, we fall back honestly to a
timeline player that speaks descriptions on a clock and can open the
video in the default player.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path

import wx

try:
    import wx.media
    HAVE_MEDIA = True
except Exception:
    HAVE_MEDIA = False

from . import VERSION_STRING, media, setup_helper, vision
from .core import (ADVERT_ACTIONS, MODES, EXPORTERS, Settings, Timeline,
                   fmt_time, fmt_time_spoken)
from .demo import demo_timeline
from .diagnostics import diagnostics_text
from .prepare import prepare
from .speech import Speaker

MODE_LABELS = {"gaps": "Gaps (describe in pauses)",
               "pause": "Pause (pause video, describe, resume)",
               "extended": "Extended (pause, richer detail)",
               "quiet": "Quiet (only when I ask)"}
ADVERT_LABELS = {"describe": "Describe adverts fully",
                 "announce": "Announce adverts and play them",
                 "skip_announce": "Auto-skip adverts, announced",
                 "skip_silent": "Auto-skip adverts silently"}

HELP_TEXT = f"""{VERSION_STRING}. Help.

Control O: open a video file.
Space or K: play or pause.
Left and Right arrows: back or forward 10 seconds.
Shift Left and Right: back or forward 60 seconds.
Up and Down arrows: volume.
W: what just happened?
R: read on-screen text now.
D: describe the scene now.
T: transcript around this moment.
A: advert segment actions: describe, skip, or go back.
M: cycle description mode: gaps, pause, extended, quiet.
V: voice picker.
P: preparation progress.
E: export description track.
F1: this help.
Escape: stop speech.

First time: press Set up for me. It checks everything, opens the
right download page for anything missing, and downloads the
description model with spoken progress. No command prompt, ever.
Then open a video and press Prepare description. Or press Demo to
hear the app straight away with canned descriptions.
"""


class MainFrame(wx.Frame):
    def __init__(self):
        super().__init__(None, title=VERSION_STRING, size=(900, 700))
        self.settings = Settings.load()
        self.speaker = Speaker(self.settings.voice_name,
                               self.settings.speech_rate,
                               self.settings.speech_volume)
        self.timeline = Timeline()
        self.video_path = ""
        self.position = 0.0          # seconds, timeline clock fallback
        self.playing = False
        self.volume = 80
        self._spoken_cues = set()
        self._announced_segments = set()
        self._paused_for_description = False
        self._preparing = False
        self._cancel_prepare = False
        self._last_progress = "Nothing prepared yet."
        self._media = None
        self._build_ui()
        self.timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_tick, self.timer)
        self.timer.Start(250)
        self.status(f"{VERSION_STRING} ready. First time? Press Set up "
                    "for me. Or press Demo, or Control O to open a video.")
        self.speaker.say(f"{VERSION_STRING} ready.")

    # ------------------------------------------------------------ UI build
    def _build_ui(self):
        panel = wx.Panel(self)
        sizer = wx.BoxSizer(wx.VERTICAL)

        def add_label(text):
            lbl = wx.StaticText(panel, label=text)
            sizer.Add(lbl, 0, wx.LEFT | wx.TOP, 8)
            return lbl

        add_label("Status")
        self.status_text = wx.TextCtrl(
            panel, style=wx.TE_READONLY | wx.TE_MULTILINE, size=(-1, 60))
        self.status_text.SetName("Status")
        sizer.Add(self.status_text, 0, wx.EXPAND | wx.ALL, 8)

        row = wx.BoxSizer(wx.HORIZONTAL)
        self.open_btn = wx.Button(panel, label="&Open video (Ctrl+O)")
        self.prepare_btn = wx.Button(panel, label="&Prepare description")
        self.demo_btn = wx.Button(panel, label="De&mo")
        self.check_btn = wx.Button(panel, label="Check my &laptop")
        for btn in (self.open_btn, self.prepare_btn, self.demo_btn,
                    self.check_btn):
            row.Add(btn, 0, wx.ALL, 4)
        sizer.Add(row, 0, wx.LEFT, 4)

        row_setup = wx.BoxSizer(wx.HORIZONTAL)
        self.setup_btn = wx.Button(
            panel, label="&Set up for me (first time)")
        self.setup_btn.SetName(
            "Set up for me. Checks FFmpeg and Ollama and downloads "
            "the description model with spoken progress.")
        row_setup.Add(self.setup_btn, 0, wx.ALL, 4)
        sizer.Add(row_setup, 0, wx.LEFT, 4)

        row2 = wx.BoxSizer(wx.HORIZONTAL)
        self.play_btn = wx.Button(panel, label="&Play / Pause (Space)")
        self.back_btn = wx.Button(panel, label="Back 10 seconds")
        self.fwd_btn = wx.Button(panel, label="Forward 10 seconds")
        for btn in (self.play_btn, self.back_btn, self.fwd_btn):
            row2.Add(btn, 0, wx.ALL, 4)
        sizer.Add(row2, 0, wx.LEFT, 4)

        add_label("Time")
        self.time_slider = wx.Slider(panel, value=0, minValue=0,
                                     maxValue=1000,
                                     style=wx.SL_HORIZONTAL)
        self.time_slider.SetName("Time slider")
        sizer.Add(self.time_slider, 0, wx.EXPAND | wx.ALL, 8)
        self.time_label = wx.StaticText(panel, label="0:00 of 0:00")
        sizer.Add(self.time_label, 0, wx.LEFT, 8)

        add_label("Description mode (M cycles)")
        self.mode_choice = wx.Choice(
            panel, choices=[MODE_LABELS[m] for m in MODES])
        self.mode_choice.SetSelection(MODES.index(self.settings.mode))
        self.mode_choice.SetName("Description mode")
        sizer.Add(self.mode_choice, 0, wx.EXPAND | wx.ALL, 8)

        add_label("Advert handling")
        self.advert_choice = wx.Choice(
            panel, choices=[ADVERT_LABELS[a] for a in ADVERT_ACTIONS])
        self.advert_choice.SetSelection(
            ADVERT_ACTIONS.index(self.settings.advert_action))
        self.advert_choice.SetName("Advert handling")
        sizer.Add(self.advert_choice, 0, wx.EXPAND | wx.ALL, 8)

        add_label("Vision model (local, via Ollama)")
        self.model_choice = wx.ComboBox(
            panel, value=self.settings.model, choices=vision.MODEL_CHOICES,
            style=wx.CB_DROPDOWN)
        self.model_choice.SetName("Vision model")
        sizer.Add(self.model_choice, 0, wx.EXPAND | wx.ALL, 8)

        add_label("Description voice")
        voices = self.speaker.voices() or ["(default voice)"]
        self.voice_choice = wx.Choice(panel, choices=voices)
        if self.settings.voice_name in voices:
            self.voice_choice.SetSelection(voices.index(self.settings.voice_name))
        self.voice_choice.SetName("Description voice")
        sizer.Add(self.voice_choice, 0, wx.EXPAND | wx.ALL, 8)

        row3 = wx.BoxSizer(wx.HORIZONTAL)
        self.what_btn = wx.Button(panel, label="&What just happened? (W)")
        self.read_btn = wx.Button(panel, label="&Read text (R)")
        self.describe_btn = wx.Button(panel, label="&Describe scene (D)")
        self.advert_btn = wx.Button(panel, label="&Advert actions (A)")
        self.export_btn = wx.Button(panel, label="&Export (E)")
        for btn in (self.what_btn, self.read_btn, self.describe_btn,
                    self.advert_btn, self.export_btn):
            row3.Add(btn, 0, wx.ALL, 4)
        sizer.Add(row3, 0, wx.LEFT, 4)

        add_label("Description log (Enter seeks to that moment)")
        self.log_list = wx.ListBox(panel, style=wx.LB_SINGLE)
        self.log_list.SetName("Description log")
        sizer.Add(self.log_list, 1, wx.EXPAND | wx.ALL, 8)

        if HAVE_MEDIA:
            self._media = wx.media.MediaCtrl(panel, style=wx.SIMPLE_BORDER)
            self._media.SetName("Video player")
            self._media.SetSize((320, 180))
            sizer.Add(self._media, 0, wx.ALL, 8)
            self.Bind(wx.media.EVT_MEDIA_LOADED, self._on_media_loaded,
                      self._media)
            self.Bind(wx.media.EVT_MEDIA_FINISHED, self._on_media_finished,
                      self._media)

        panel.SetSizer(sizer)

        # menu
        menu_bar = wx.MenuBar()
        file_menu = wx.Menu()
        file_menu.Append(wx.ID_OPEN, "&Open video\tCtrl+O")
        file_menu.Append(wx.ID_ANY, "&Prepare description")
        file_menu.Append(wx.ID_ANY, "&Export description track\tE")
        file_menu.AppendSeparator()
        file_menu.Append(wx.ID_EXIT, "E&xit")
        menu_bar.Append(file_menu, "&File")
        help_menu = wx.Menu()
        help_menu.Append(wx.ID_ABOUT, "&About")
        help_menu.Append(wx.ID_HELP, "&Help\tF1")
        menu_bar.Append(help_menu, "&Help")
        self.SetMenuBar(menu_bar)

        # events
        self.open_btn.Bind(wx.EVT_BUTTON, lambda e: self.open_video())
        self.prepare_btn.Bind(wx.EVT_BUTTON, lambda e: self.start_prepare())
        self.demo_btn.Bind(wx.EVT_BUTTON, lambda e: self.load_demo())
        self.check_btn.Bind(wx.EVT_BUTTON, lambda e: self.check_laptop())
        self.setup_btn.Bind(wx.EVT_BUTTON, lambda e: self.setup_for_me())
        self.play_btn.Bind(wx.EVT_BUTTON, lambda e: self.toggle_play())
        self.back_btn.Bind(wx.EVT_BUTTON, lambda e: self.seek_by(-10))
        self.fwd_btn.Bind(wx.EVT_BUTTON, lambda e: self.seek_by(10))
        self.what_btn.Bind(wx.EVT_BUTTON, lambda e: self.what_just_happened())
        self.read_btn.Bind(wx.EVT_BUTTON, lambda e: self.read_text_now())
        self.describe_btn.Bind(wx.EVT_BUTTON, lambda e: self.describe_now())
        self.advert_btn.Bind(wx.EVT_BUTTON, lambda e: self.advert_actions())
        self.export_btn.Bind(wx.EVT_BUTTON, lambda e: self.export_track())
        self.mode_choice.Bind(wx.EVT_CHOICE, self._on_mode_choice)
        self.advert_choice.Bind(wx.EVT_CHOICE, self._on_advert_choice)
        self.voice_choice.Bind(wx.EVT_CHOICE, self._on_voice_choice)
        self.time_slider.Bind(wx.EVT_SLIDER, self._on_slider)
        self.log_list.Bind(wx.EVT_LISTBOX_DCLICK, self._on_log_activate)
        self.Bind(wx.EVT_MENU, self._on_menu)
        self.Bind(wx.EVT_CHAR_HOOK, self._on_key)
        self.Bind(wx.EVT_CLOSE, self._on_close)

    # ------------------------------------------------------------ helpers
    def status(self, message: str, speak: bool = False):
        self.status_text.SetValue(message)
        if speak:
            self.speaker.say(message)

    def announce(self, message: str):
        self.status(message)
        self.speaker.say(message)

    def current_time(self) -> float:
        if self._media is not None and self.video_path:
            try:
                return self._media.Tell() / 1000.0
            except Exception:
                pass
        return self.position

    def duration(self) -> float:
        if self._media is not None and self.video_path:
            try:
                length = self._media.Length() / 1000.0
                if length > 0:
                    return length
            except Exception:
                pass
        return self.timeline.duration

    def refresh_log(self):
        self.log_list.Clear()
        for cue in self.timeline.cues:
            self.log_list.Append(cue.label())
        for seg in self.timeline.segments:
            self.log_list.Append(f"[{fmt_time(seg.start)}] {seg.spoken()}")

    def save_settings(self):
        self.settings.model = self.model_choice.GetValue().strip() \
            or vision.DEFAULT_MODEL
        try:
            self.settings.save()
        except Exception as exc:
            self.announce(f"Warning: settings could not be saved: {exc}")

    # ------------------------------------------------------------ actions
    def open_video(self):
        with wx.FileDialog(
                self, "Open video file",
                defaultDir=self.settings.last_folder,
                wildcard="Video files (*.mp4;*.mkv;*.webm;*.mov;*.avi)"
                         "|*.mp4;*.mkv;*.webm;*.mov;*.avi|All files|*.*",
                style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        self.video_path = path
        self.settings.last_folder = str(Path(path).parent)
        self.save_settings()
        self.position = 0.0
        self._spoken_cues.clear()
        self._announced_segments.clear()
        loaded = False
        if self._media is not None:
            try:
                loaded = self._media.Load(path)
            except Exception:
                loaded = False
        try:
            info = media.probe(path)
            self.timeline = Timeline(
                title=info["title"] or Path(path).stem,
                duration=info["duration"])
            msg = (f"Opened {Path(path).name}, "
                   f"{fmt_time_spoken(info['duration'])} long. "
                   "Press Prepare description.")
        except Exception as exc:
            msg = f"Opened {Path(path).name}. Warning: {exc}"
        if not loaded:
            msg += (" Integrated playback could not load this file, so "
                    "descriptions will play on the timeline clock. "
                    "Press O with Shift to open it in your default player.")
        self.announce(msg)
        self.refresh_log()

    def load_demo(self):
        self.timeline = demo_timeline()
        self.video_path = ""
        self.position = 0.0
        self._spoken_cues.clear()
        self._announced_segments.clear()
        self.refresh_log()
        self.announce("Demo loaded: a morning at the salon, 3 minutes, "
                      "with a sponsor advert at 50 seconds. Press Play, "
                      "or W, R, D, A and M to explore.")

    def start_prepare(self):
        if not self.video_path:
            self.announce("Open a video first with Control O, "
                          "or press Demo.")
            return
        if self._preparing:
            self._cancel_prepare = True
            self.announce("Cancelling preparation.")
            return
        self.save_settings()
        self._preparing = True
        self._cancel_prepare = False
        self.prepare_btn.SetLabel("Cancel preparation")

        def progress(message):
            self._last_progress = message
            wx.CallAfter(self.status, message)
            if any(k in message for k in ("percent", "ready", "done",
                                          "Detected", "Warning", "not",
                                          "Still waiting", "Describing frame",
                                          "Checking Ollama", "Model ",
                                          "first description")):
                wx.CallAfter(self.speaker.say, message)

        def work():
            try:
                tl = prepare(self.video_path, self.settings,
                             progress=progress,
                             cancel=lambda: self._cancel_prepare)
                wx.CallAfter(self._prepare_done, tl, None)
            except Exception as exc:
                wx.CallAfter(self._prepare_done, None, str(exc))

        threading.Thread(target=work, daemon=True).start()
        self.announce("Preparing description. Progress will be spoken. "
                      "Press P any time to hear where it is up to.")

    def _prepare_done(self, timeline, error):
        self._preparing = False
        self.prepare_btn.SetLabel("&Prepare description")
        if timeline is not None:
            self.timeline = timeline
            self.refresh_log()
        if error:
            self.announce("Preparation hit a problem: " + error)
        else:
            self.announce("Description ready. Press Play.")

    def setup_for_me(self):
        """One-button setup: check, guide, download model. No console."""
        if getattr(self, "_setting_up", False):
            self._cancel_setup = True
            self.announce("Cancelling setup.")
            return
        self._setting_up = True
        self._cancel_setup = False
        self.setup_btn.SetLabel("Cancel setup")
        model = self.model_choice.GetValue().strip() or vision.DEFAULT_MODEL
        self.announce("Checking what Scene Descriptus needs.")

        def progress(message):
            wx.CallAfter(self.status, message)
            wx.CallAfter(self.speaker.say, message)

        def work():
            try:
                state = setup_helper.setup_state(
                    model, self.settings.ollama_url)
                progress(setup_helper.setup_summary(state, model))
                if not state["ollama_running"]:
                    setup_helper.open_download("ollama")
                    raise RuntimeError(
                        "I opened the Ollama download page in your "
                        "browser. Install Ollama, open it once so it "
                        "is running, then come back and press Set up "
                        "for me again. I will download the model for "
                        "you, no command prompt.")
                if not state["model_ready"]:
                    progress(f"Downloading the description model "
                             f"{model}, "
                             f"{setup_helper.model_size_text(model)}. "
                             "This is one time only. Progress will "
                             "be spoken every 10 percent.")
                    setup_helper.pull_model(
                        model, self.settings.ollama_url,
                        progress=progress,
                        cancel=lambda: self._cancel_setup)
                if not state["ffmpeg"]:
                    setup_helper.open_download("ffmpeg")
                    raise RuntimeError(
                        "The model is ready, but FFmpeg is missing. "
                        "I opened the FFmpeg download page. Install "
                        "the release full build, then restart Scene "
                        "Descriptus and press Set up for me again.")
                wx.CallAfter(self._setup_done, None)
            except Exception as exc:
                wx.CallAfter(self._setup_done, str(exc))

        threading.Thread(target=work, daemon=True).start()

    def _setup_done(self, error):
        self._setting_up = False
        self.setup_btn.SetLabel("&Set up for me (first time)")
        if error:
            self.announce(error)
        else:
            self.announce("All set. Open a video with Control O, "
                          "then press Prepare description.")

    def check_laptop(self):
        self.announce("Checking your laptop. One moment.")
        def work():
            text = diagnostics_text(self.settings.ollama_url,
                                    self.model_choice.GetValue().strip()
                                    or vision.DEFAULT_MODEL)
            out = Path.home() / "Scene-Descriptus-laptop-check.txt"
            try:
                out.write_text(text, encoding="utf-8")
            except Exception:
                out = None
            wx.CallAfter(self._check_done, text, out)
        threading.Thread(target=work, daemon=True).start()

    def _check_done(self, text, out_path):
        self.status(text)
        summary = text.strip().splitlines()[-1] if text.strip() else ""
        msg = summary
        if out_path:
            msg += f" Full check saved to {out_path}."
        self.speaker.say(msg)
        with wx.MessageDialog(self, text, "Check my laptop",
                              wx.OK | wx.ICON_INFORMATION) as dlg:
            dlg.ShowModal()

    def toggle_play(self):
        if self.playing:
            self.pause()
        else:
            self.play()

    def play(self):
        if self._media is not None and self.video_path:
            try:
                self._media.Play()
            except Exception:
                pass
        self.playing = True
        self.announce(f"Playing from {fmt_time(self.current_time())}.")

    def pause(self):
        if self._media is not None and self.video_path:
            try:
                self._media.Pause()
            except Exception:
                pass
        self.position = self.current_time()
        self.playing = False
        self.announce(f"Paused at {fmt_time(self.position)}.")

    def seek_to(self, seconds: float, announce=True):
        seconds = max(0.0, min(seconds, self.duration() or seconds))
        self.position = seconds
        if self._media is not None and self.video_path:
            try:
                self._media.Seek(int(seconds * 1000))
            except Exception:
                pass
        self._spoken_cues = {i for i, c in enumerate(self.timeline.cues)
                             if c.start < seconds}
        if announce:
            self.announce(fmt_time(seconds))

    def seek_by(self, delta: float):
        self.seek_to(self.current_time() + delta)

    def what_just_happened(self):
        self.announce(self.timeline.what_just_happened(self.current_time()))

    def read_text_now(self):
        t = self.current_time()
        ocr_cues = [c for c in self.timeline.cues
                    if c.kind == "ocr" and c.start <= t]
        if ocr_cues:
            self.announce(ocr_cues[-1].text)
            return
        cue = self.timeline.cue_at_or_before(t)
        if cue and "On-screen text:" in cue.text:
            self.announce("On-screen text: " +
                          cue.text.split("On-screen text:", 1)[1].strip())
            return
        if not self.video_path:
            self.announce("No on-screen text in the demo at this moment.")
            return
        self.announce("Reading the screen now.")
        threading.Thread(target=self._ocr_now, args=(t,), daemon=True).start()

    def _ocr_now(self, at):
        import tempfile
        try:
            with tempfile.TemporaryDirectory() as tmp:
                frame = str(Path(tmp) / "now.jpg")
                media.extract_frame(self.video_path, at, frame)
                text = vision.ocr_image(frame)
            if text is None:
                wx.CallAfter(self.announce, vision.OCR_HELP)
            elif text:
                wx.CallAfter(self.announce, "On-screen text: " + text)
            else:
                wx.CallAfter(self.announce,
                             "No readable text on screen right now.")
        except Exception as exc:
            wx.CallAfter(self.announce, f"Read text failed: {exc}")

    def describe_now(self):
        t = self.current_time()
        cue = self.timeline.cue_at_or_before(t)
        if not self.video_path:
            self.announce(cue.text if cue else
                          "Nothing described yet. Press Play first.")
            return
        self.announce("Describing this scene now.")
        threading.Thread(target=self._describe_now, args=(t,),
                         daemon=True).start()

    def _describe_now(self, at):
        import tempfile
        try:
            with tempfile.TemporaryDirectory() as tmp:
                frame = str(Path(tmp) / "now.jpg")
                media.extract_frame(self.video_path, at, frame)
                model = vision.check_model(
                    self.model_choice.GetValue().strip()
                    or vision.DEFAULT_MODEL, self.settings.ollama_url,
                    progress=lambda m: wx.CallAfter(self.announce, m))
                text = vision.describe_frame(
                    frame, model=model,
                    base_url=self.settings.ollama_url,
                    progress=lambda m: wx.CallAfter(self.announce, m),
                    detail="extended" if self.settings.mode == "extended"
                    else self.settings.detail)
            wx.CallAfter(self.announce, text)
        except Exception as exc:
            wx.CallAfter(self.announce, str(exc))

    def advert_actions(self):
        t = self.current_time()
        seg = self.timeline.segment_at(t)
        if seg is None:
            upcoming = [s for s in self.timeline.segments if s.start > t]
            if upcoming:
                nxt = upcoming[0]
                self.announce(f"Not in an advert. Next: {nxt.spoken()} "
                              f"at {fmt_time(nxt.start)}.")
            else:
                self.announce("No advert segments detected in this video.")
            return
        with wx.SingleChoiceDialog(
                self, seg.spoken() + ". What would you like?",
                "Advert actions",
                ["Describe this advert", "Skip this advert",
                 "Go back to advert start", "Keep playing"]) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            choice = dlg.GetSelection()
        if choice == 0:
            cues = self.timeline.cues_between(seg.start, seg.end)
            self.announce(" ".join(c.text for c in cues) or
                          "No description for this advert yet.")
        elif choice == 1:
            self.seek_to(seg.end)
            self.announce("Skipped. Back to the video.")
        elif choice == 2:
            self.seek_to(seg.start)

    def export_track(self):
        if not self.timeline.cues:
            self.announce("Nothing to export yet. Prepare a description "
                          "or load the Demo first.")
            return
        with wx.FileDialog(
                self, "Export description track",
                defaultFile=(self.timeline.title or "description") + ".srt",
                wildcard="SubRip (*.srt)|*.srt|WebVTT (*.vtt)|*.vtt|"
                         "Text (*.txt)|*.txt|JSON (*.json)|*.json",
                style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        ext = Path(path).suffix.lower().lstrip(".")
        exporter = EXPORTERS.get(ext, EXPORTERS["txt"])
        try:
            Path(path).write_text(exporter(self.timeline), encoding="utf-8")
            self.announce(f"Exported {len(self.timeline.cues)} description "
                          f"lines to {path}.")
        except Exception as exc:
            self.announce(f"Export failed: {exc}")

    def cycle_mode(self):
        idx = (MODES.index(self.settings.mode) + 1) % len(MODES)
        self.settings.mode = MODES[idx]
        self.mode_choice.SetSelection(idx)
        self.save_settings()
        self.announce("Description mode: " + MODE_LABELS[self.settings.mode])

    # ------------------------------------------------------------ events
    def _on_mode_choice(self, event):
        self.settings.mode = MODES[self.mode_choice.GetSelection()]
        self.save_settings()
        self.announce("Description mode: " + MODE_LABELS[self.settings.mode])

    def _on_advert_choice(self, event):
        self.settings.advert_action = \
            ADVERT_ACTIONS[self.advert_choice.GetSelection()]
        self.save_settings()
        self.announce("Advert handling: " +
                      ADVERT_LABELS[self.settings.advert_action])

    def _on_voice_choice(self, event):
        name = self.voice_choice.GetStringSelection()
        self.settings.voice_name = "" if name == "(default voice)" else name
        self.speaker.configure(voice_name=self.settings.voice_name)
        self.save_settings()
        self.speaker.say(f"Voice test. {VERSION_STRING}.")

    def _on_slider(self, event):
        dur = self.duration()
        if dur > 0:
            self.seek_to(dur * self.time_slider.GetValue() / 1000.0,
                         announce=False)

    def _on_log_activate(self, event):
        idx = self.log_list.GetSelection()
        if 0 <= idx < len(self.timeline.cues):
            self.seek_to(self.timeline.cues[idx].start)
            self.announce(self.timeline.cues[idx].text)

    def _on_media_loaded(self, event):
        self.announce("Video loaded and ready to play.")

    def _on_media_finished(self, event):
        self.playing = False
        self.announce("Video finished.")

    def _on_menu(self, event):
        label = event.GetEventObject().FindItemById(event.GetId())
        text = label.GetItemLabelText() if label else ""
        if event.GetId() == wx.ID_OPEN:
            self.open_video()
        elif event.GetId() == wx.ID_EXIT:
            self.Close()
        elif event.GetId() == wx.ID_ABOUT:
            with wx.MessageDialog(
                    self,
                    VERSION_STRING + "\n\nOn-device video description. "
                    "Open a downloaded video, prepare a description, "
                    "and listen. Nothing leaves your laptop.",
                    "About", wx.OK | wx.ICON_INFORMATION) as dlg:
                dlg.ShowModal()
        elif event.GetId() == wx.ID_HELP:
            self.show_help()
        elif "Prepare" in text:
            self.start_prepare()
        elif "Export" in text:
            self.export_track()

    def show_help(self):
        self.status(HELP_TEXT)
        with wx.MessageDialog(self, HELP_TEXT, "Help",
                              wx.OK | wx.ICON_INFORMATION) as dlg:
            dlg.ShowModal()

    def _on_key(self, event):
        key = event.GetKeyCode()
        if event.ControlDown() and key == ord("O"):
            self.open_video()
            return
        # Don't steal typing in text/combo controls.
        focus = wx.Window.FindFocus()
        if isinstance(focus, (wx.TextCtrl, wx.ComboBox)) and \
                key not in (wx.WXK_ESCAPE, wx.WXK_F1):
            event.Skip()
            return
        if key == wx.WXK_F1:
            self.show_help()
        elif key == wx.WXK_ESCAPE:
            self.speaker.stop()
            self.status("Speech stopped.")
        elif key in (wx.WXK_SPACE, ord("K")) and \
                not isinstance(focus, wx.Button):
            self.toggle_play()
        elif key == wx.WXK_LEFT:
            self.seek_by(-60 if event.ShiftDown() else -10)
        elif key == wx.WXK_RIGHT:
            self.seek_by(60 if event.ShiftDown() else 10)
        elif key == wx.WXK_UP:
            self.volume = min(100, self.volume + 10)
            self._apply_volume()
            self.announce(f"Volume {self.volume} percent.")
        elif key == wx.WXK_DOWN:
            self.volume = max(0, self.volume - 10)
            self._apply_volume()
            self.announce(f"Volume {self.volume} percent.")
        elif key == ord("W"):
            self.what_just_happened()
        elif key == ord("R"):
            self.read_text_now()
        elif key == ord("D"):
            self.describe_now()
        elif key == ord("A"):
            self.advert_actions()
        elif key == ord("M"):
            self.cycle_mode()
        elif key == ord("V"):
            self.voice_choice.SetFocus()
            self.announce("Voice picker. Arrow keys choose, "
                          "the new voice speaks a test line.")
        elif key == ord("P"):
            self.announce(self._last_progress)
        elif key == ord("E"):
            self.export_track()
        elif key == ord("T"):
            t = self.current_time()
            lines = [c.text for c in self.timeline.transcript
                     if abs(c.start - t) <= 15]
            self.announce(" ".join(lines) or
                          "No transcript lines around this moment.")
        else:
            event.Skip()

    def _apply_volume(self):
        if self._media is not None:
            try:
                self._media.SetVolume(self.volume / 100.0)
            except Exception:
                pass

    def _on_tick(self, event):
        dur = self.duration()
        if self.playing and (self._media is None or not self.video_path):
            self.position += 0.25
            if dur and self.position >= dur:
                self.position = dur
                self.playing = False
                self.announce("Video finished.")
        t = self.current_time()
        self.time_label.SetLabel(f"{fmt_time(t)} of {fmt_time(dur)}")
        if dur > 0 and wx.Window.FindFocus() is not self.time_slider:
            self.time_slider.SetValue(int(1000 * t / dur))
        if not self.playing:
            return
        # advert handling
        seg = self.timeline.segment_at(t)
        if seg is not None and id(seg) not in self._announced_segments:
            self._announced_segments.add(id(seg))
            action = self.settings.advert_action
            if action in ("skip_announce", "skip_silent"):
                if action == "skip_announce":
                    self.speaker.say(f"Skipping {seg.spoken()}.")
                self.seek_to(seg.end, announce=False)
                return
            if action == "announce":
                self.speaker.say(seg.spoken() + ". Press A to skip.")
        # description cues
        if self.settings.mode == "quiet":
            return
        for i, cue in enumerate(self.timeline.cues):
            if i in self._spoken_cues or cue.start > t:
                continue
            if cue.start < t - 6:   # stale, don't blurt old lines
                self._spoken_cues.add(i)
                continue
            self._spoken_cues.add(i)
            if self.settings.mode in ("pause", "extended") and \
                    self._media is not None and self.video_path:
                try:
                    self._media.Pause()
                except Exception:
                    pass
                self.speaker.say(cue.text)
                # resume after a rough speech estimate
                words = max(1, len(cue.text.split()))
                wx.CallLater(int(words * 420), self._resume_after_pause)
            else:
                self.speaker.say(cue.text)
            self.status(cue.label())

    def _resume_after_pause(self):
        if self.playing and self._media is not None and self.video_path:
            try:
                self._media.Play()
            except Exception:
                pass

    def _on_close(self, event):
        self.save_settings()
        self.speaker.stop()
        event.Skip()


def main():
    app = wx.App(False)
    frame = MainFrame()
    frame.Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
