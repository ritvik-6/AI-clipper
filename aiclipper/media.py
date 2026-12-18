"""Local media probing helpers."""

import os
import re
import subprocess
import sys
from pathlib import Path


def run_ytdlp(args, cookies_used=False):
    """Run yt-dlp and return a useful, credential-safe failure message."""
    cmd = [sys.executable, "-m", "yt_dlp", *args]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        detail = (result.stderr or "") + "\n" + (result.stdout or "")
        if re.search(r"HTTP Error 403|HTTP Error 401|403 Forbidden", detail, re.IGNORECASE):
            if cookies_used:
                session = (os.environ.get("YTDLP_COOKIES_FROM_BROWSER")
                           or ("configured cookie file" if os.environ.get("YTDLP_COOKIES_FILE") else "Chrome"))
                next_step = (
                    f"The {session} session was also denied. Refresh that session and retry, "
                    "or upload the video file."
                )
            else:
                next_step = (
                    "If this is a video you can access, configure YTDLP_COOKIES_FROM_BROWSER "
                    "(for example, chrome or firefox) and restart the app, or download the video "
                    "in your browser and upload the file."
                )
            raise RuntimeError(
                "yt-dlp was denied by the video host (HTTP 403). The app retried with another "
                f"format. {next_step} Do not share your browser cookies."
            )
        lines = [line.strip() for line in detail.splitlines() if line.strip()]
        safe_line = next((line for line in reversed(lines)
                          if "error:" in line.lower() and "http" not in line.lower()), None)
        if safe_line:
            safe_line = re.sub(r"https?://\S+", "<URL>", safe_line)
        raise RuntimeError("yt-dlp: " + (safe_line or "Download failed. Check the link and try again."))


def get_video(source: str, workdir: Path) -> Path:
    """Return a local video path. Downloads with yt-dlp if source is a URL."""
    if re.match(r"^https?://", source):
        print("[1/5] Downloading video with yt-dlp...")
        workdir.mkdir(parents=True, exist_ok=True)
        out_tpl = str(workdir / "source.%(ext)s")
        common = ["--retries", "3", "--fragment-retries", "3", "--extractor-retries", "2",
                  "--retry-sleep", "http:exp=1:5", "--retry-sleep", "fragment:exp=1:5"]
        cookie_file = os.environ.get("YTDLP_COOKIES_FILE")
        cookie_browser = os.environ.get("YTDLP_COOKIES_FROM_BROWSER")
        if cookie_file:
            common.extend(["--cookies", cookie_file])
        elif cookie_browser:
            common.extend(["--cookies-from-browser", cookie_browser])
        formats = ("bv*[height<=720]+ba/b[height<=720]/b", "best[height<=720]/best")
        attempts = [(format_selector, common, bool(cookie_file or cookie_browser))
                    for format_selector in formats]
        if not cookie_file and not cookie_browser:
            attempts.append((formats[0], [*common, "--cookies-from-browser", "chrome"], True))
        last_error = None
        for attempt, (format_selector, args, cookies_used) in enumerate(attempts, 1):
            for stale in workdir.glob("source.*"):
                if stale.is_file():
                    stale.unlink()
            try:
                if cookies_used and not cookie_file and not cookie_browser:
                    print("   Retrying with your Chrome session...")
                run_ytdlp([*args, "-f", format_selector, "--concurrent-fragments", "4",
                           "--merge-output-format", "mp4", "-o", out_tpl, source],
                          cookies_used=cookies_used)
                downloaded = [path for path in workdir.glob("source.*")
                              if path.is_file() and not path.name.endswith((".part", ".ytdl"))]
                if downloaded:
                    return downloaded[0]
                raise RuntimeError("yt-dlp completed but did not create a video file.")
            except RuntimeError as error:
                last_error = error
                if attempt < len(attempts):
                    print("   Download format was rejected; retrying with a compatible single-file format...")
        raise last_error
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
