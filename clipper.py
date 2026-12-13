#!/usr/bin/env python3
"""
clipper.py - turn a long video into short vertical clips with burned-in,
word-highlighted subtitles.

Pipeline:
  video -> faster-whisper (word timestamps) -> LLM picks highlights
        -> ffmpeg cut + 9:16 reframe + ASS subtitles -> out/clip_XX.mp4

Usage:
  python clipper.py video.mp4 --clips 5
  python clipper.py "https://youtube.com/watch?v=..." --clips 3 --mode crop
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def load_env(path=".env"):
    """Tiny .env loader: KEY=value lines, no extra package needed."""
    p = Path(__file__).resolve().parent / path
    if not p.exists():
        p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()

# --------------------------------------------------------------------------
# 1. Input
# --------------------------------------------------------------------------

def get_video(source: str, workdir: Path) -> Path:
    """Return a local video path. Downloads with yt-dlp if source is a URL."""
    if re.match(r"^https?://", source):
        print("[1/5] Downloading video with yt-dlp...")
        out_tpl = str(workdir / "source.%(ext)s")
        subprocess.run(
            ["yt-dlp", "-f", "bv*[height<=720]+ba/b[height<=720]/b",
             "--concurrent-fragments", "4",
             "--merge-output-format", "mp4", "-o", out_tpl, source],
            check=True,
        )
        return next(workdir.glob("source.*"))
    p = Path(source)
    if not p.exists():
        sys.exit(f"File not found: {source}")
    return p


# --------------------------------------------------------------------------
# 2. Transcription (word-level timestamps)
# --------------------------------------------------------------------------

def load_audio(video: Path):
    """Decode audio with ffmpeg to 16kHz mono float32 (avoids PyAV issues)."""
    import numpy as np
    raw = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", str(video), "-vn",
         "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
        check=True, capture_output=True,
    ).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe(video: Path, model_size: str, cache: Path, on_progress=None):
    """Returns (segments, words). Cached to JSON so reruns are instant."""
    if cache.exists():
        print("[2/5] Using cached transcript.")
        data = json.loads(cache.read_text(encoding="utf-8"))
        return data["segments"], data["words"]

    from faster_whisper import WhisperModel

    print(f"[2/5] Transcribing with faster-whisper ({model_size})...")
    try:
        model = WhisperModel(model_size, device="auto", compute_type="auto")
    except Exception:
        model = WhisperModel(model_size, device="cpu", compute_type="int8",
                             cpu_threads=os.cpu_count() or 4)

    audio = load_audio(video)
    print(f"   audio loaded: {len(audio) / 16000:.0f}s of audio", flush=True)
    seg_iter, info = model.transcribe(
        audio, word_timestamps=True, vad_filter=True,
        beam_size=1, condition_on_previous_text=False,
    )
    segments, words = [], []
    for seg in seg_iter:
        if on_progress:
            on_progress(min(1, seg.end / info.duration))
        segments.append({"start": seg.start, "end": seg.end, "text": seg.text.strip()})
        for w in seg.words or []:
            words.append({"start": w.start, "end": w.end, "word": w.word.strip()})
        print(f"   ...{seg.end:7.1f}s / {info.duration:.0f}s", end="\r")
    print()

    cache.write_text(
        json.dumps({"segments": segments, "words": words}, ensure_ascii=False),
        encoding="utf-8",
    )
    return segments, words


# --------------------------------------------------------------------------
# 3. Highlight selection (LLM)
# --------------------------------------------------------------------------

PROMPT = """You are an expert short-form video editor (TikTok / Reels / Shorts).

Below is a timestamped transcript of a long video. Pick the {n} best moments
to turn into standalone vertical clips.

Rules:
- Each clip must be between {min_len} and {max_len} seconds long.
- Start on a strong hook (a bold claim, question, surprise, or story opener).
- It must be a complete thought: setup -> payoff. Never cut mid-sentence.
- Clips must not overlap.
- Prefer emotional, funny, controversial, or high-value insight moments.
- Use the exact timestamps from the transcript (start of the first line you
  include, end of the last line you include).

Return ONLY a JSON array, no prose, no markdown fences. Each item:
{{"start": <seconds>, "end": <seconds>, "score": <1-100>, "title": "<short catchy title>", "reason": "<why it works>"}}

TRANSCRIPT:
{transcript}
"""


PROVIDERS = {
    # name: (base_url, api-key env var, default model)
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY", "gemini-3.8-flash"),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    "ollama": ("http://localhost:11434/v1", None, "llama3.1:8b"),
    "anthropic": (None, "ANTHROPIC_API_KEY", "claude-sonnet-4-6"),
}
# Free tiers / small local models have small limits, so long transcripts are
# split into chunks and each chunk is asked separately.
CHUNK_CHARS = {"gemini": 40000, "groq": 12000, "ollama": 6000, "anthropic": 80000}


def call_llm(prompt, provider, model):
    base_url, key_env, _ = PROVIDERS[provider]
    if provider == "anthropic":
        import anthropic
        msg = anthropic.Anthropic().messages.create(
            model=model, max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in msg.content if b.type == "text")
    from openai import OpenAI
    client = OpenAI(base_url=base_url, api_key=os.environ.get(key_env, "ollama") if key_env else "ollama")
    r = client.chat.completions.create(
        model=model, temperature=0.3,
        messages=[{"role": "user", "content": prompt}],
    )
    return r.choices[0].message.content


def call_llm_retry(prompt, provider, model, tries=6):
    """Retry on overloaded (503) / rate limit (429) with growing waits."""
    import time
    for attempt in range(1, tries + 1):
        try:
            return call_llm(prompt, provider, model)
        except Exception as e:
            msg = str(e)
            transient = any(c in msg for c in ("503", "429", "500", "502", "504", "overload", "timeout"))
            if not transient or attempt == tries:
                raise
            wait = min(60, 5 * 2 ** (attempt - 1))
            print(f"   LLM busy ({msg[:40]}...), retry {attempt}/{tries - 1} in {wait}s")
            time.sleep(wait)


def parse_json_list(text):
    text = re.sub(r"```(?:json)?", "", text).strip()
    start, end = text.find("["), text.rfind("]")
    return json.loads(text[start:end + 1])


def chunk_segments(segments, max_chars):
    chunks, cur, size = [], [], 0
    for s in segments:
        line = f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}"
        if cur and size + len(line) > max_chars:
            chunks.append(cur)
            cur, size = [], 0
        cur.append(line)
        size += len(line) + 1
    if cur:
        chunks.append(cur)
    return chunks


def pick_highlights(segments, n, min_len, max_len, provider, model):
    print(f"[3/5] Asking {provider}/{model} for the best {n} moments...")
    chunks = chunk_segments(segments, CHUNK_CHARS[provider])
    per_chunk = n if len(chunks) == 1 else min(n, 3)
    candidates = []
    for i, lines in enumerate(chunks, 1):
        prompt = PROMPT.format(n=per_chunk, min_len=min_len, max_len=max_len,
                               transcript="\n".join(lines))
        try:
            found = parse_json_list(call_llm_retry(prompt, provider, model))
            candidates += [c for c in found if c["end"] > c["start"]]
        except Exception as e:
            print(f"   chunk {i}/{len(chunks)} failed: {e}; skipping")

    # best first, drop overlaps and out-of-range lengths
    candidates.sort(key=lambda c: -float(c.get("score", 0)))
    picked = []
    for c in candidates:
        length = c["end"] - c["start"]
        if length < min_len - 5 or length > max_len + 10:
            continue
        if any(c["start"] < p["end"] and c["end"] > p["start"] for p in picked):
            continue
        picked.append(c)
        if len(picked) == n:
            break
    if not picked:
        sys.exit("The LLM returned no usable clips. Try a bigger model or --min/--max.")
    return picked


def snap_to_words(clip, words, max_len):
    """Snap clip edges to word boundaries and enforce max length."""
    inside = [w for w in words if w["end"] > clip["start"] and w["start"] < clip["end"]]
    if not inside:
        return clip
    s = max(0.0, inside[0]["start"] - 0.15)
    e = inside[-1]["end"] + 0.35
    if e - s > max_len + 5:
        e = s + max_len + 5
    return {**clip, "start": s, "end": e}


# --------------------------------------------------------------------------
# 4. Subtitles (ASS with active-word highlight)
# --------------------------------------------------------------------------

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{outline},3,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

HIGHLIGHT = r"{\c&H00E5FF&}"   # yellow-ish (BGR)
NORMAL = r"{\c&HFFFFFF&}"      # white


def ass_time(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def build_ass(words, clip_start, clip_end, path: Path,
              font="Arial", size=84, words_per_chunk=3, upper=True, highlight=None):
    ws = [w for w in words if w["start"] >= clip_start - 0.05 and w["end"] <= clip_end + 0.05]
    lines = [ASS_HEADER.format(font=font, size=size, outline=6, margin_v=520)]

    for i in range(0, len(ws), words_per_chunk):
        chunk = ws[i:i + words_per_chunk]
        labels = [(w["word"].upper() if upper else w["word"]).replace("{", "(").replace("}", ")")
                  for w in chunk]
        for j, w in enumerate(chunk):
            start = w["start"] - clip_start
            # show until next word starts (or this word ends, for the last one)
            end = (chunk[j + 1]["start"] if j + 1 < len(chunk) else w["end"]) - clip_start
            end = max(end, start + 0.05)
            parts = []
            for k, lab in enumerate(labels):
                parts.append(((highlight or HIGHLIGHT) if k == j else NORMAL) + lab)
            text = " ".join(parts)
            lines.append(
                f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{text}"
            )
    path.write_text("\n".join(lines), encoding="utf-8")


# --------------------------------------------------------------------------
# 5. Render with ffmpeg
# --------------------------------------------------------------------------

def render_clip(video: Path, clip, ass_name: str, out_name: str, cwd: Path, mode: str):
    """Runs ffmpeg inside `cwd` so the ASS filename needs no path escaping."""
    dur = clip["end"] - clip["start"]
    if mode == "crop":
        vf = f"crop=ih*9/16:ih,scale=1080:1920,ass={ass_name}"
        cmd_filter = ["-vf", vf]
    else:  # blur: full video centered over a cheap blurred background
        fc = (
            "[0:v]split=2[a][b];"
            "[a]scale=270:480:force_original_aspect_ratio=increase,"
            "crop=270:480,boxblur=6:2,scale=1080:1920[bg];"
            "[b]scale=1080:-2[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,ass={ass_name}[v]"
        )
        cmd_filter = ["-filter_complex", fc, "-map", "[v]", "-map", "0:a?"]

    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-ss", f"{clip['start']:.2f}", "-t", f"{dur:.2f}",
        "-i", str(Path(video).resolve()),
        *cmd_filter,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        out_name,
    ]
    subprocess.run(cmd, check=True, cwd=str(cwd))


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="AI video clipper")
    ap.add_argument("source", help="video file path or URL")
    ap.add_argument("--clips", type=int, default=5, help="number of clips")
    ap.add_argument("--min", type=int, default=25, dest="min_len", help="min clip seconds")
    ap.add_argument("--max", type=int, default=60, dest="max_len", help="max clip seconds")
    ap.add_argument("--whisper", default="small",
                    help="whisper model: tiny/base/small/medium/large-v3")
    ap.add_argument("--mode", choices=["blur", "crop"], default="blur",
                    help="blur = full video over blurred bg, crop = center crop")
    ap.add_argument("--provider", choices=list(PROVIDERS), default=os.environ.get("LLM_PROVIDER", "groq"),
                    help="LLM for picking highlights (groq has a free tier, ollama is local)")
    ap.add_argument("--llm", default=os.environ.get("LLM_MODEL"), help="override the provider's default model name")
    ap.add_argument("--list-models", action="store_true",
                    help="print the models your key can use for --provider, then exit")
    ap.add_argument("--out", default="out", help="output folder")
    ap.add_argument("--font", default="Arial")
    ap.add_argument("--no-upper", action="store_true", help="don't uppercase subtitles")
    args = ap.parse_args()

    if args.list_models:
        base_url, key_env, _ = PROVIDERS[args.provider]
        if args.provider == "anthropic":
            sys.exit("Use the Anthropic docs for model names.")
        from openai import OpenAI
        key = os.environ.get(key_env, "ollama") if key_env else "ollama"
        for m in sorted(OpenAI(base_url=base_url, api_key=key).models.list(), key=lambda m: m.id):
            print(m.id)
        return

    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found. Install it and make sure it's on your PATH.")
    _, key_env, default_model = PROVIDERS[args.provider]
    if key_env and not os.environ.get(key_env):
        sys.exit(f"Set the {key_env} environment variable first.")
    llm_model = args.llm or default_model

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    video = get_video(args.source, out)
    segments, words = transcribe(video, args.whisper, out / "transcript.json")
    if not words:
        sys.exit("No speech detected.")

    clips = pick_highlights(segments, args.clips, args.min_len, args.max_len, args.provider, llm_model)
    clips = [snap_to_words(c, words, args.max_len) for c in clips]

    print(f"[4/5] Rendering {len(clips)} clips...")
    meta = []
    for i, clip in enumerate(clips, 1):
        ass_name = f"clip_{i:02d}.ass"
        out_name = f"clip_{i:02d}.mp4"
        build_ass(words, clip["start"], clip["end"], out / ass_name,
                  font=args.font, upper=not args.no_upper)
        print(f"   clip {i}: {clip['start']:.1f}s -> {clip['end']:.1f}s  "
              f"| {clip.get('title', '')}")
        render_clip(video, clip, ass_name, out_name, out, args.mode)
        meta.append({**clip, "file": out_name})

    (out / "clips.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[5/5] Done. Clips saved in ./{out}/")


if __name__ == "__main__":
    main()