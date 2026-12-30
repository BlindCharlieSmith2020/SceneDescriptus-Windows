"""Generate a tiny synthetic test video with ffmpeg (no copyrighted media).

Usage: python tools/make_sample_video.py [output.mp4]
Creates 12 seconds: colour scenes with big on-screen text and a tone,
plus a sidecar .srt so caption/advert detection can be tested.
"""
import subprocess
import sys
from pathlib import Path

out = Path(sys.argv[1] if len(sys.argv) > 1 else "sample-video.mp4")
cmd = [
    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
    "-f", "lavfi", "-i", "color=c=navy:s=640x360:d=4:r=25",
    "-f", "lavfi", "-i", "color=c=darkred:s=640x360:d=4:r=25",
    "-f", "lavfi", "-i", "color=c=darkgreen:s=640x360:d=4:r=25",
    "-f", "lavfi", "-i", "sine=frequency=440:duration=12",
    "-filter_complex",
    "[0:v]drawtext=text='Scene one - the salon':fontsize=36:"
    "fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2[v0];"
    "[1:v]drawtext=text='SilkShine shampoo advert':fontsize=36:"
    "fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2[v1];"
    "[2:v]drawtext=text='Scene three - the reveal':fontsize=36:"
    "fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2[v2];"
    "[v0][v1][v2]concat=n=3:v=1:a=0[v]",
    "-map", "[v]", "-map", "3:a", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-shortest", str(out),
]
subprocess.run(cmd, check=True)
srt = out.with_suffix(".srt")
srt.write_text(
    "1\n00:00:01,000 --> 00:00:03,500\nWelcome to the salon.\n\n"
    "2\n00:00:04,500 --> 00:00:07,500\n"
    "This video is sponsored by SilkShine. Use code CHARLIE.\n\n"
    "3\n00:00:09,000 --> 00:00:11,500\nLook at the reveal, beautiful!\n",
    encoding="utf-8")
print(f"Wrote {out} and {srt}")
