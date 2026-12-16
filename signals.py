"""signals.py - free local signals (audio loudness, scene cuts) + fused timeline for the LLM.
No API, no extra pip packages: only ffmpeg/ffprobe + numpy."""
import json
import re
import subprocess
from pathlib import Path

import numpy as np


def probe_duration(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", str(video)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def audio_energy(video):
    """Loudness per second, normalised so 1.0 = the video's own 95th percentile."""
    try:
        raw = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-i", str(video), "-vn", "-ac", "1",
             "-ar", "16000", "-f", "s16le", "-"], check=True, capture_output=True).stdout
    except subprocess.CalledProcessError:
        return []                       # no audio track
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    k = len(a) // 16000
    if k == 0:
        return []
    rms = np.sqrt((a[:k * 16000].reshape(k, 16000) ** 2).mean(axis=1))
    ref = max(float(np.percentile(rms, 95)), 1e-6)
    return [round(float(min(1.5, x / ref)), 2) for x in rms]


def scene_cuts(video, threshold=0.3):
    """Timestamps of scene changes (ffmpeg scene detection on a downscaled copy)."""
    r = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(video), "-an", "-vf",
         f"scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True)
    return [round(float(t), 2) for t in re.findall(r"pts_time:([\d.]+)", r.stderr)]


def analyze(video, words, cache=None):
    """Returns {duration, energy[per sec], cuts[], wps, kind: 'speech'|'visual'}."""
    sig = None
    if cache and Path(cache).exists():
        try:
            sig = json.loads(Path(cache).read_text(encoding="utf-8"))
        except Exception:
            sig = None
    if sig is None:
        print("   analysing audio + scene cuts...")
        dur = probe_duration(video) or (words[-1]["end"] if words else 0.0)
        sig = {"duration": dur, "energy": audio_energy(video), "cuts": scene_cuts(video)}
        if cache:
            Path(cache).write_text(json.dumps(sig), encoding="utf-8")
    dur = sig["duration"] or 1.0
    sig["wps"] = round(len(words) / dur, 2)           # words per second of total video
    sig["kind"] = "speech" if sig["wps"] >= 1.2 else "visual"
    return sig


def stats(sig, a, b):
    """(peak loudness, mean loudness, scene cuts) inside [a, b)."""
    e = sig["energy"][int(a):int(b) + 1]
    cuts = sum(1 for c in sig["cuts"] if a <= c < b)
    return (max(e) if e else 0.0, (sum(e) / len(e)) if e else 0.0, cuts)


def fuse(sentences, sig, bin_s=5, gap=4):
    """One timeline: sentences tagged with LOUD / cuts, plus 'no speech' bins where
    something happens (loud or cutting) but nobody talks."""
    items = []
    for s in sentences:
        pk, _, cuts = stats(sig, s["start"], s["end"])
        tags = (["LOUD"] if pk >= 0.9 else []) + ([f"{cuts} cuts"] if cuts else [])
        text = (f"({', '.join(tags)}) " if tags else "") + s["text"]
        items.append({"start": s["start"], "end": s["end"], "text": text})

    prev = 0.0
    for s in sentences + [{"start": sig["duration"], "end": sig["duration"]}]:
        if s["start"] - prev > gap:
            t = prev
            while t < s["start"]:
                e = min(t + bin_s, s["start"])
                pk, _, cuts = stats(sig, t, e)
                if pk >= 0.4 or cuts:
                    items.append({"start": t, "end": e,
                                  "text": f"(no speech) loud={pk:.1f} cuts={cuts}"})
                t = e
        prev = max(prev, s["end"])
    return sorted(items, key=lambda x: x["start"])