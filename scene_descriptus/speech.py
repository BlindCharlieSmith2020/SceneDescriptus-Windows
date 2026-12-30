"""Speech output: Windows SAPI via win32com, else pyttsx3, else console.

Never silent: if no speech engine works, text is printed and the GUI
shows it in the status line / log for NVDA.
"""
from __future__ import annotations

import threading


class Speaker:
    def __init__(self, voice_name: str = "", rate: int = 0, volume: int = 100):
        self.voice_name = voice_name
        self.rate = rate
        self.volume = volume
        self._engine = None
        self._kind = None
        self._lock = threading.Lock()
        self._init()

    def _init(self):
        # 1) Windows SAPI directly (best voice list on Charlie's laptop)
        try:
            import win32com.client  # type: ignore
            self._engine = win32com.client.Dispatch("SAPI.SpVoice")
            self._kind = "sapi"
            self._apply()
            return
        except Exception:
            pass
        # 2) pyttsx3 (cross-platform fallback)
        try:
            import pyttsx3  # type: ignore
            self._engine = pyttsx3.init()
            self._kind = "pyttsx3"
            self._apply()
            return
        except Exception:
            pass
        self._engine = None
        self._kind = "console"

    def _apply(self):
        try:
            if self._kind == "sapi":
                self._engine.Rate = max(-10, min(10, self.rate))
                self._engine.Volume = max(0, min(100, self.volume))
                if self.voice_name:
                    for voice in self._engine.GetVoices():
                        if voice.GetDescription() == self.voice_name:
                            self._engine.Voice = voice
                            break
            elif self._kind == "pyttsx3":
                self._engine.setProperty("rate", 175 + self.rate * 15)
                self._engine.setProperty("volume", self.volume / 100.0)
                if self.voice_name:
                    for voice in self._engine.getProperty("voices"):
                        if voice.name == self.voice_name:
                            self._engine.setProperty("voice", voice.id)
                            break
        except Exception:
            pass

    @property
    def kind(self) -> str:
        return self._kind

    def voices(self):
        names = []
        try:
            if self._kind == "sapi":
                names = [v.GetDescription() for v in self._engine.GetVoices()]
            elif self._kind == "pyttsx3":
                names = [v.name for v in self._engine.getProperty("voices")]
        except Exception:
            names = []
        return names

    def say(self, text: str, interrupt: bool = False):
        text = " ".join(str(text).split())
        if not text:
            return
        if self._kind == "console" or self._engine is None:
            print(f"[Scene Descriptus] {text}", flush=True)
            return
        def _speak():
            with self._lock:
                try:
                    if self._kind == "sapi":
                        flags = 3 if interrupt else 1  # async (+ purge)
                        self._engine.Speak(text, flags)
                    else:
                        if interrupt:
                            self._engine.stop()
                        self._engine.say(text)
                        self._engine.runAndWait()
                except Exception:
                    print(f"[Scene Descriptus] {text}", flush=True)
        threading.Thread(target=_speak, daemon=True).start()

    def stop(self):
        try:
            if self._kind == "sapi":
                self._engine.Speak("", 3)
            elif self._kind == "pyttsx3":
                self._engine.stop()
        except Exception:
            pass

    def configure(self, voice_name=None, rate=None, volume=None):
        if voice_name is not None:
            self.voice_name = voice_name
        if rate is not None:
            self.rate = rate
        if volume is not None:
            self.volume = volume
        self._apply()
