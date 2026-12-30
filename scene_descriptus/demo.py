"""Demo mode: canned descriptions so Charlie can hear the UI with no model."""
from __future__ import annotations

from .core import Cue, Segment, Timeline


def demo_timeline() -> Timeline:
    tl = Timeline(title="Demo video — a morning at the salon", duration=180)
    tl.cues = [
        Cue(2, 8, "A bright hair salon. A woman in a red jacket, the "
                  "presenter, pushes open the glass door and looks around, "
                  "unimpressed."),
        Cue(14, 20, "On-screen text: 'Tabatha's Salon Takeover'. The "
                    "presenter folds her arms as staff freeze mid-haircut."),
        Cue(30, 38, "Close-up: a stylist's hands shake slightly while "
                    "holding scissors. The presenter raises one eyebrow."),
        Cue(52, 60, "Advert: a shiny shampoo bottle spins under studio "
                     "lights. Text reads 'SilkShine, now with argan oil'.",
            "advert"),
        Cue(78, 86, "Back in the salon. The owner wipes her eyes with a "
                     "tissue while the presenter softens and puts a hand "
                     "on her shoulder."),
        Cue(110, 118, "The team repaints a wall pale green. Someone "
                       "laughs, paint on their cheek."),
        Cue(145, 153, "Reveal: the renovated salon gleams. Staff gasp, "
                       "then cheer and hug each other."),
        Cue(168, 176, "The presenter walks out into sunshine, smiling "
                       "to camera. End credits roll."),
    ]
    tl.transcript = [
        Cue(4, 9, "Right. Let's see what we're dealing with here."),
        Cue(32, 37, "You call this a workstation?"),
        Cue(80, 87, "I just want my salon to survive."),
        Cue(147, 152, "Oh my goodness, it's beautiful!"),
    ]
    tl.segments = [Segment(50, 75, "sponsor", 0.9, "demo",
                           "SilkShine shampoo advert")]
    tl.sort()
    return tl
