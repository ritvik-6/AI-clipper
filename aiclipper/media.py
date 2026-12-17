"""Local media probing helpers."""

import os
import re
import subprocess
import sys
from pathlib import Path


def run_ytdlp(args):
    """Run yt-dlp; on failure, self-update and retry once."""
    cmd = [sys.executable, "-m", "yt_dlp", *args]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print("yt-dlp failed, updating and retrying...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp"],
                       capture_output=True)
        result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        lines = (result.stderr or "").strip().splitlines()
        raise RuntimeError("yt-dlp: " + (lines[-1] if lines else "unknown error"))


def get_video(source: str, workdir: Path) -> Path:
    """Return a local video path. Downloads with yt-dlp if source is a URL."""
    if re.match(r"^https?://", source):
        print("[1/5] Downloading video with yt-dlp...")
        out_tpl = str(workdir / "source.%(ext)s")
        run_ytdlp(["-f", "bv*[height<=720]+ba/b[height<=720]/b",
           "--concurrent-fragments", "4",
           "--merge-output-format", "mp4",
           "-o", out_tpl, source])
        return next(workdir.glob("source.*"))
    path = Path(source)
    if not path.exists():
        sys.exit(f"File not found: {source}")
    return path


def load_audio(video: Path):
    """Decode audio with ffmpeg to 16kHz mono float32 (avoids PyAV issues)."""
    import numpy as np
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", str(video), "-vn",
         "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
        check=True, capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def probe_duration(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(video)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0
