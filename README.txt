Scene Descriptus, version 2027.0.3, build 367
On-device video description for Charlie's Windows laptop.
NVDA-first. Nothing leaves your laptop. No model weights bundled.

SIMPLE START (the .exe)
1. Unzip SceneDescriptus-Windows.zip.
2. Double-click SceneDescriptus.exe. That is the whole install.
   No Python, no install.bat, no run.bat, no command prompt.
3. First time, press the "Set up for me (first time)" button.
   It checks FFmpeg and Ollama, opens the right download page
   for anything missing, and downloads the description model
   (qwen3-vl:4b, about 3.3 gigabytes, one time only) with spoken
   progress every 10 percent. Press it again to cancel.
   If it opens the Ollama page: install Ollama, open it once,
   come back and press Set up for me again.
4. Press Demo to hear it straight away, no model needed.
5. Control O opens a video you downloaded yourself, for example
   with DownAccess. Press Prepare description. Progress is
   spoken, never silent. Then press Play.

WHAT IT DOES
Probes the file, reads captions if present, finds scene changes,
samples frames, describes them with a local vision model through
Ollama, reads on-screen text with tesseract OCR if installed,
detects likely advert and sponsor segments, and speaks
description while you watch. Adverts can be described, announced,
or auto-skipped. Export SRT, WebVTT, text or JSON.

KEYBOARD
Control O open video. Space or K play or pause.
Left and Right back or forward 10 seconds.
Shift Left and Right back or forward 60 seconds.
Up and Down volume.
W what just happened. R read on-screen text now.
D describe the scene now. T transcript around this moment.
A advert actions. M cycle description mode.
V voice picker. P preparation progress. E export.
F1 help. Escape stop speech.

MODES
Gaps: describe in pauses, no ducking by default.
Pause: pause video, describe, resume.
Extended: pause with richer detail.
Quiet: only speak when you ask.
Advert handling is separate: describe fully, announce and play,
auto-skip announced, or auto-skip silently. Skipping is a seek,
nothing is deleted, A lets you go back.

HONEST LIMITATIONS
- File in, description out. It does not take over YouTube
  playback or skip adverts inside YouTube itself.
- The AI can be wrong. It never names private people from faces.
- Description quality and speed depend on your laptop and model.
- Integrated playback uses wx.media. If a file will not load
  there, descriptions still play on the timeline clock and the
  app says so.
- The .exe is unsigned, so Windows SmartScreen may warn the
  first time: choose More info, then Run anyway.
- Personal use: describing videos you lawfully downloaded for
  your own accessibility.

FOR DEVELOPERS (building the .exe)
On Windows: double-click build_exe.bat, or run the GitHub
Actions workflow "Build Scene Descriptus Windows exe"
(.github/workflows/build-windows.yml, windows-latest). Both use
PyInstaller with SceneDescriptus.spec to make one windowed
dist\SceneDescriptus.exe. Models are never bundled.

Enjoy, Charlie. Scene Descriptus is yours.

If the model seems not to respond: first frame loads the model and
can take a few minutes. This build speaks every frame and every
20 seconds while waiting, checks the selected model is really
downloaded before starting, and Check my laptop reports selected,
installed and loaded models. Silence is a bug; press P for progress.
