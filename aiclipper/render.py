"""Video rendering and clip concatenation."""

import subprocess
from pathlib import Path


def render_clip(video: Path, clip, ass_name: str, out_name: str, cwd: Path, mode: str, on_progress=None):
    """Runs ffmpeg inside `cwd` so the ASS filename needs no path escaping."""
    duration = clip["end"] - clip["start"]
    if mode == "crop":
        video_filter = f"crop=ih*9/16:ih,scale=1080:1920,ass={ass_name}"
        filters = ["-vf", video_filter]
    else:
        filter_complex = (
            "[0:v]split=2[a][b];"
            "[a]scale=270:480:force_original_aspect_ratio=increase,"
            "crop=270:480,boxblur=6:2,scale=1080:1920[bg];"
            "[b]scale=1080:-2[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,ass={ass_name}[v]"
        )
        filters = ["-filter_complex", filter_complex, "-map", "[v]", "-map", "0:a?"]

    command = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{clip['start']:.2f}", "-t", f"{duration:.2f}",
        "-i", str(Path(video).resolve()),
        *filters,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        out_name,
    ]
    if not on_progress:
        subprocess.run(command, check=True, cwd=str(cwd))
        return
    command[1:1] = ["-nostats", "-progress", "pipe:1"]
    with subprocess.Popen(command, cwd=str(cwd), stdout=subprocess.PIPE,
                          text=True, encoding="utf-8", errors="replace") as process:
        for line in process.stdout:
            key, _, value = line.strip().partition("=")
            if key == "out_time_us" and duration > 0:
                try:
                    on_progress(min(1, max(0, int(value) / 1_000_000 / duration)))
                except ValueError:
                    pass
        code = process.wait()
    if code:
        raise subprocess.CalledProcessError(code, command)


def concat_clips(files, out_name, cwd):
    """Join already-rendered clips (same encode settings) into one video."""
    cwd = Path(cwd)
    (cwd / "story_list.txt").write_text("".join(f"file '{file}'\n" for file in files), encoding="utf-8")
    base = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "story_list.txt"]
    try:
        subprocess.run(base + ["-c", "copy", "-movflags", "+faststart", out_name],
                       check=True, cwd=str(cwd))
    except subprocess.CalledProcessError:
        subprocess.run(base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                               "-movflags", "+faststart", out_name],
                       check=True, cwd=str(cwd))
