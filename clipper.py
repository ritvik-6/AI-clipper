#!/usr/bin/env python3
"""
clipper.py - turn a long video into short vertical clips with burned-in,
word-highlighted subtitles.

Pipeline:
  video -> faster-whisper (word timestamps) -> sentences -> LLM picks highlights
        -> snap to sentence boundaries -> ffmpeg cut + 9:16 + ASS subtitles
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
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
# Token usage tracking (saved to usage.json, counts only this app's calls)
# --------------------------------------------------------------------------

USAGE_FILE = Path(__file__).resolve().parent / "usage.json"
_USAGE_LOCK = threading.Lock()


def _today():
    return time.strftime("%Y-%m-%d", time.gmtime())  # UTC day


def _load_usage():
    try:
        return json.loads(USAGE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"total": 0, "prompt": 0, "completion": 0, "calls": 0, "days": {}}


def record_usage(prompt_tokens, completion_tokens):
    p, c = int(prompt_tokens or 0), int(completion_tokens or 0)
    with _USAGE_LOCK:
        u = _load_usage()
        u["prompt"] += p
        u["completion"] += c
        u["total"] += p + c
        u["calls"] += 1
        u["days"][_today()] = u["days"].get(_today(), 0) + p + c
        USAGE_FILE.write_text(json.dumps(u), encoding="utf-8")


def usage_summary():
    u = _load_usage()
    today = u["days"].get(_today(), 0)
    try:
        limit = int(os.environ.get("DAILY_TOKEN_LIMIT", "0") or 0)
    except ValueError:
        limit = 0
    return {
        "total": u["total"], "prompt": u["prompt"], "completion": u["completion"],
        "calls": u["calls"], "today": today, "daily_limit": limit,
        "remaining": max(0, limit - today) if limit else None,
    }


# --------------------------------------------------------------------------
# 1. Input
# --------------------------------------------------------------------------
def run_ytdlp(args):
    """Run yt-dlp; on failure, self-update and retry once."""
    cmd = [sys.executable, "-m", "yt_dlp", *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("yt-dlp failed, updating and retrying...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-U", "yt-dlp"],
                       capture_output=True)
        r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        lines = (r.stderr or "").strip().splitlines()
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

    try:
        audio = load_audio(video)
    except subprocess.CalledProcessError:
        audio = []          # video has no audio track
    if len(audio) == 0:
        cache.write_text(json.dumps({"segments": [], "words": []}), encoding="utf-8")
        return [], []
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
# 3. Sentences + highlight selection (LLM)
# --------------------------------------------------------------------------

END_PUNCT = (".", "?", "!", "…")


def build_sentences(words, gap=0.9):
    """Group words into real sentences (ends on . ? ! or a long pause)."""
    sents, cur = [], []
    for k, w in enumerate(words):
        cur.append(w)
        nxt = words[k + 1] if k + 1 < len(words) else None
        ends = w["word"].rstrip("\"')”’").endswith(END_PUNCT)
        pause = nxt is not None and nxt["start"] - w["end"] > gap
        if ends or pause or nxt is None:
            sents.append({
                "start": cur[0]["start"], "end": cur[-1]["end"],
                "text": " ".join(x["word"] for x in cur),
            })
            cur = []
    return sents


PROMPT = """You are an expert short-form video editor (TikTok / Reels / Shorts).

Below is a timestamped transcript of a long video, one full sentence per line.
Pick the {n} best moments to turn into standalone vertical clips.

Rules:
- Aim for roughly {min_len} to {max_len} seconds, but these are guidelines.
  A complete, meaningful clip matters MORE than hitting the exact length.
- Start at the beginning of a sentence with a strong hook (bold claim,
  question, surprise, story opener).
- End at the end of a sentence, only AFTER the payoff, answer, or conclusion
  has been fully delivered. Never cut a thought in half.
- The clip must make sense with no outside context.
- Clips must not overlap.
- Prefer emotional, funny, controversial, or high-value insight moments.
- Use the exact timestamps from the transcript lines (start of the first line
  you include, end of the last line you include).

Return ONLY a JSON array, no prose, no markdown fences. Each item:
{{"start": <seconds>, "end": <seconds>, "score": <1-100>, "title": "<short catchy title>", "reason": "<why it works>"}}

TRANSCRIPT:
{transcript}
"""


PROVIDERS = {
    # name: (base_url, api-key env var, default model)
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    "ollama": ("http://localhost:11434/v1", None, "llama3.1:8b"),
    "anthropic": (None, "ANTHROPIC_API_KEY", "claude-sonnet-4-6"),
}
CHUNK_CHARS = {"groq": 12000, "ollama": 6000, "anthropic": 80000}


def call_llm(prompt, provider, model):
    base_url, key_env, _ = PROVIDERS[provider]
    if provider == "anthropic":
        import anthropic
        msg = anthropic.Anthropic().messages.create(
            model=model, max_tokens=2000,
            messages=[{"role": "user", "content": prompt}],
        )
        u = getattr(msg, "usage", None)
        if u:
            record_usage(u.input_tokens, u.output_tokens)
        return "".join(b.text for b in msg.content if b.type == "text")
    from openai import OpenAI
    client = OpenAI(base_url=base_url, api_key=os.environ.get(key_env, "ollama") if key_env else "ollama")
    r = client.chat.completions.create(
        model=model, temperature=0.3,
        messages=[{"role": "user", "content": prompt}],
    )
    u = getattr(r, "usage", None)
    if u:
        record_usage(u.prompt_tokens, u.completion_tokens)
    return r.choices[0].message.content


def call_llm_retry(prompt, provider, model, tries=6):
    """Retry on overloaded (503) / rate limit (429) with growing waits."""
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


def snap_to_sentences(clip, sents, min_len, max_len):
    """Start on a sentence start, end on a sentence end. Min/max are soft:
    short clips grow to finish the thought, long ones are trimmed only past 1.5x max."""
    if not sents:
        return clip
    hard_max = max_len * 1.5
    i = next((k for k, s in enumerate(sents) if s["end"] > clip["start"]), len(sents) - 1)
    j = max(i, max((k for k, s in enumerate(sents) if s["start"] < clip["end"]), default=i))

    def dur():
        return sents[j]["end"] - sents[i]["start"]

    while dur() < min_len and j + 1 < len(sents):
        j += 1
    while dur() < min_len and i > 0:
        i -= 1
    while dur() > hard_max and j > i:
        j -= 1
    return {**clip, "start": max(0.0, sents[i]["start"] - 0.2), "end": sents[j]["end"] + 0.4}


def pick_highlights(sentences, n, min_len, max_len, provider, model):
    print(f"[3/5] Asking {provider}/{model} for the best {n} moments...")
    chunks = chunk_segments(sentences, CHUNK_CHARS[provider])
    per_chunk = n if len(chunks) == 1 else min(n, 3)
    candidates = []
    for i, lines in enumerate(chunks, 1):
        prompt = PROMPT.format(n=per_chunk, min_len=min_len, max_len=max_len,
                               transcript="\n".join(lines))
        try:
            found = parse_json_list(call_llm_retry(prompt, provider, model))
            for c in found:
                try:
                    c["start"], c["end"] = float(c["start"]), float(c["end"])
                    c["score"] = float(c.get("score", 0))
                except (KeyError, TypeError, ValueError):
                    continue
                if c["end"] > c["start"]:
                    candidates.append(c)
        except Exception as e:
            print(f"   chunk {i}/{len(chunks)} failed: {e}; skipping")

    candidates.sort(key=lambda c: -c["score"])
    picked = []
    for c in candidates:
        c = snap_to_sentences(c, sentences, min_len, max_len)
        if any(c["start"] < p["end"] and c["end"] > p["start"] for p in picked):
            continue
        picked.append(c)
        if len(picked) == n:
            break
    if not picked:
        sys.exit("The LLM returned no usable clips. Try a different model or length settings.")
    return picked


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
# 6. Storyline: order the clips into one compilation video
# --------------------------------------------------------------------------

STORY_PROMPT = """You are a YouTube editor. Below are short clips cut from one video.
Arrange them into ONE compilation with a clear storyline: strongest hook first,
a logical build in the middle, a satisfying ending. You may drop clips that do
not fit. Use each clip at most once.

Return ONLY a JSON object, no prose, no markdown fences:
{{"title": "<YouTube title, under 70 characters>", "description": "<2-3 sentence YouTube description>", "order": [<clip numbers in playing order>]}}

CLIPS:
{clips}
"""


def plan_story(clips, provider, model):
    lines = "\n".join(
        f"{c['index']}. [{c['start']:.0f}s-{c['end']:.0f}s] {c['title']} - {c['reason']}"
        for c in clips
    )
    raw = call_llm_retry(STORY_PROMPT.format(clips=lines), provider, model)
    raw = re.sub(r"```(?:json)?", "", raw).strip()
    data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    valid = {c["index"] for c in clips}
    order, seen = [], set()
    for k in data.get("order", []):
        try:
            k = int(k)
        except (TypeError, ValueError):
            continue
        if k in valid and k not in seen:
            order.append(k)
            seen.add(k)
    if not order:
        order = [c["index"] for c in clips]
    return {
        "title": str(data.get("title") or "Highlights")[:100],
        "description": str(data.get("description") or ""),
        "order": order,
    }


def concat_clips(files, out_name, cwd):
    """Join already-rendered clips (same encode settings) into one video."""
    cwd = Path(cwd)
    (cwd / "story_list.txt").write_text("".join(f"file '{f}'\n" for f in files), encoding="utf-8")
    base = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "story_list.txt"]
    try:
        subprocess.run(base + ["-c", "copy", "-movflags", "+faststart", out_name],
                       check=True, cwd=str(cwd))
    except subprocess.CalledProcessError:   # fall back to re-encoding
        subprocess.run(base + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
                               "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                               "-movflags", "+faststart", out_name],
                       check=True, cwd=str(cwd))


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def find_clips(video, words, n, min_len, max_len, provider, model, cache_dir):
    """Caption-independent finder (see shorts.py). Returns clips with title/description/hashtags."""
    import shorts
    ask = lambda p: call_llm_retry(p, provider, model)
    return shorts.find_clips(video, words, build_sentences(words), n, min_len, max_len, ask,
                             snap_to_sentences, Path(cache_dir) / "signals.json",
                             chunk_segments, CHUNK_CHARS[provider])


def main():
    ap = argparse.ArgumentParser(description="AI video clipper")
    ap.add_argument("source", help="video file path or URL")
    ap.add_argument("--clips", type=int, default=5, help="number of clips")
    ap.add_argument("--min", type=int, default=20, dest="min_len", help="min clip seconds (soft)")
    ap.add_argument("--max", type=int, default=45, dest="max_len", help="max clip seconds (soft)")
    ap.add_argument("--whisper", default="small",
                    help="whisper model: tiny/base/small/medium/large-v3")
    ap.add_argument("--mode", choices=["blur", "crop"], default="blur",
                    help="blur = full video over blurred bg, crop = center crop")
    ap.add_argument("--provider", choices=list(PROVIDERS), default=os.environ.get("LLM_PROVIDER", "groq"),
                    help="LLM for picking highlights")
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
    clips = find_clips(video, words, args.clips, args.min_len, args.max_len, args.provider, llm_model, out)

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
    u = usage_summary()
    print(f"[5/5] Done. Clips saved in ./{out}/  |  tokens today: {u['today']:,}  total: {u['total']:,}")


if __name__ == "__main__":
    main()