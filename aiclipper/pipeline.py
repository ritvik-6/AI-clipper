"""Shared download, transcription, analysis, and rendering pipeline."""

import json
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .config import PROVIDERS, STAGE_ANALYZE, STAGE_DOWNLOAD, STAGE_RENDER, STAGE_TRANSCRIBE
from .highlights import select_clips
from .media import get_video, probe_duration
from .render import render_clip
from .subtitles import build_ass
from .transcribe import transcribe
from .usage import usage_context, usage_summary


def _ass_color(hex_color):
    color = hex_color.lstrip("#")
    return "{\\c&H%s%s%s&}" % (color[4:6], color[2:4], color[0:2])


def run_pipeline(source, options, output_dir, source_dir=None, on_progress=None, render_workers=1,
                 file_url_prefix=None, usage_job_id=None):
    """Run a complete clip job; progress receives a dict of stage updates."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    source_workdir = Path(source_dir) if source_dir else out
    source_workdir.mkdir(parents=True, exist_ok=True)
    def report(**values):
        if on_progress:
            on_progress(values)

    if str(source).startswith(("http://", "https://")):
        report(stage=STAGE_DOWNLOAD, message="Downloading video", progress=0, progress_known=False)
    video = get_video(str(source), source_workdir)

    report(stage=STAGE_TRANSCRIBE, message="Preparing speech transcription", progress=0, progress_known=False)
    last_transcript_report = 0.0

    def transcript_progress(progress):
        nonlocal last_transcript_report
        now = time.monotonic()
        if now - last_transcript_report >= 1 or progress >= 1:
            report(progress=progress, progress_known=True, message="Transcribing speech")
            last_transcript_report = now

    segments, words = transcribe(video, options.get("whisper", "small"), out / "transcript.json",
                                 on_progress=transcript_progress,
                                 on_status=lambda message: report(message=message, progress_known=False))
    duration = probe_duration(video)
    report(stage=STAGE_ANALYZE, message="Finding the best moments", progress=0, progress_known=False, duration=duration)
    before = usage_summary()["total"]
    with usage_context(job_id=usage_job_id):
        picks = select_clips(video, words, options.get("clips", 5), options.get("min_len", 20),
                             options.get("max_len", 45), options.get("provider", "groq"),
                             options.get("model") or options.get("llm") or PROVIDERS[options.get("provider", "groq")][2], out)
    tokens = usage_summary()["total"] - before
    report(stage=STAGE_RENDER, message="Cutting and captioning", progress=0, progress_known=False, tokens=tokens)
    print(f"[4/5] Rendering {len(picks)} clips...")

    render_lock = threading.Lock()
    fractions = {}
    last_report = 0.0

    def render_progress(index, fraction):
        nonlocal last_report
        with render_lock:
            fractions[index] = max(fractions.get(index, 0), fraction)
            now = time.monotonic()
            if now - last_report >= 1 and picks:
                report(progress=sum(fractions.values()) / len(picks), progress_known=True)
                last_report = now

    def make(index, clip):
        started = time.perf_counter()
        ass_name, out_name = f"clip_{index:02d}.ass", f"clip_{index:02d}.mp4"
        build_ass(words, clip["start"], clip["end"], out / ass_name,
                  font=options.get("font", "Arial"), size=options.get("font_size", 84),
                  upper=options.get("upper", True),
                  highlight=_ass_color(options["highlight"]) if options.get("highlight") else None)
        print(f"   clip {index}: {clip['start']:.1f}s -> {clip['end']:.1f}s  | {clip.get('title', '')}")
        render_clip(video, clip, ass_name, out_name, out, options.get("mode", "blur"),
                    on_progress=lambda fraction: render_progress(index, fraction))
        result = {key: value for key, value in clip.items() if key not in ("why", "id")}
        if file_url_prefix:
            result["index"] = index
        result["file"] = f"{file_url_prefix}/{out_name}" if file_url_prefix else out_name
        result["render_seconds"] = round(time.perf_counter() - started, 3)
        render_progress(index, 1)
        return result

    results = []
    if render_workers > 1:
        with ThreadPoolExecutor(max_workers=render_workers) as pool:
            futures = {pool.submit(make, index, clip): index
                       for index, clip in enumerate(picks, 1)}
            completed = {}
            for future in as_completed(futures):
                completed[futures[future]] = future.result()
                results = [completed[index] for index in sorted(completed)]
                with render_lock:
                    report(clips=results)
    else:
        for index, clip in enumerate(picks, 1):
            results.append(make(index, clip))
            report(clips=results)
    (out / "clips.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    report(progress=1, clips=results, duration=duration, tokens=tokens)
    summary = usage_summary()
    print(f"[5/5] Done. Clips saved in ./{out}/  |  tokens today: {summary['today']:,}  total: {summary['total']:,}")
    return {"video": video, "duration": duration, "clips": results, "tokens": tokens}
