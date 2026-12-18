"""shorts.py - caption-independent moment finder.
fused signals -> pass 1 (finder) -> pass 2 (Shorts critic, rubric) -> hook trim -> top N."""
import json
import re
import sys
from pathlib import Path
from typing import TypedDict

from . import signals
from .config import CHUNK_CHARS
from .llm import call_llm_retry
from .usage import usage_context


class Clip(TypedDict, total=False):
    start: float
    end: float
    score: float
    why: str
    id: int
    title: str
    description: str
    hashtags: list[str]
    reason: str
    kind: str


def build_sentences(words, gap=0.9):
    """Group timestamped words into sentences and long-pause units."""
    sentences, current = [], []
    for index, word in enumerate(words):
        current.append(word)
        following = words[index + 1] if index + 1 < len(words) else None
        ends = word["word"].rstrip("\"')\u201d\u2019").endswith((".", "?", "!", "\u2026"))
        pause = following is not None and following["start"] - word["end"] > gap
        if ends or pause or following is None:
            sentences.append({"start": current[0]["start"], "end": current[-1]["end"],
                              "text": " ".join(item["word"] for item in current)})
            current = []
    return sentences


def chunk_segments(segments, max_chars):
    chunks, current, size = [], [], 0
    for segment in segments:
        line = f"[{segment['start']:.1f}-{segment['end']:.1f}] {segment['text']}"
        if current and size + len(line) > max_chars:
            chunks.append(current)
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append(current)
    return chunks


def snap_to_sentences(clip, sentences, min_len, max_len):
    if not sentences:
        return clip
    hard_max = max_len * 1.5
    i = next((k for k, sentence in enumerate(sentences) if sentence["end"] > clip["start"]), len(sentences) - 1)
    j = max(i, max((k for k, sentence in enumerate(sentences) if sentence["start"] < clip["end"]), default=i))
    def duration():
        return sentences[j]["end"] - sentences[i]["start"]
    while duration() < min_len and j + 1 < len(sentences):
        j += 1
    while duration() < min_len and i > 0:
        i -= 1
    while duration() > hard_max and j > i:
        j -= 1
    return {**clip, "start": max(0.0, sentences[i]["start"] - 0.2), "end": sentences[j]["end"] + 0.4}


def select_clips(video, words, n, min_len, max_len, provider, model, cache_dir):
    ask = lambda prompt: call_llm_retry(prompt, provider, model)
    return find_clips(video, words, build_sentences(words), n, min_len, max_len, ask,
                      snap_to_sentences, Path(cache_dir) / "signals.json",
                      chunk_segments, CHUNK_CHARS[provider])

W = {"hook": 0.30, "peak": 0.25, "payoff": 0.20, "standalone": 0.15, "loop": 0.10}

FIND_PROMPT = """You are a YouTube Shorts editor who knows exactly what gets views.

Below is a timeline of a long video. Each line is [start-end] then what happens.
Tags: LOUD = audio peak (shout, laughter, impact, crowd), "N cuts" = scene
changes, "(no speech)" = a stretch with no talking (judge it by loudness/cuts).
Detected content type: {kind}.
{hint}
Find {n} candidate moments that could work as standalone Shorts.

Rules:
- Roughly {min_len}-{max_len} seconds. Punchier beats longer.
- Must grab attention within the first 1-2 seconds.
- Complete setup -> payoff. Must make sense with no outside context.
- Candidates must not overlap. Use exact timestamps from the lines.

Return ONLY a JSON array, no prose, no fences:
[{{"start": <sec>, "end": <sec>, "score": <1-100>, "why": "<short>"}}]

TIMELINE:
{timeline}
"""

HINTS = {
    "speech": "Judge mainly by what is said: bold claim, story, insight, conflict, emotion.",
    "visual": "Speech may be minor or absent. Judge by action: audio peaks, rapid cuts, "
              "reactions, surprising or satisfying moments.",
}

CRITIC_PROMPT = """You are a brutal YouTube Shorts critic. Most clips are mediocre; score honestly.

For EACH candidate give 0-10 scores:
hook (grabs in the first 2 seconds), peak (emotional / funny / surprising / wow peak),
payoff (delivers within ~30s), standalone (makes sense without context),
loop (ending invites a rewatch, nothing dangling).
Also give:
- hook_at: the absolute second where the strongest hook really begins (= start if the clip already opens with it)
- title: under 60 chars, curiosity-driven, must not lie about the content
- description: 1-2 sentences with searchable keywords
- hashtags: 4-6, include #shorts
- reason: one line on why it would or wouldn't perform

Return ONLY a JSON array, no prose, no fences:
[{{"id": <id>, "hook": 0, "peak": 0, "payoff": 0, "standalone": 0, "loop": 0, "hook_at": 0, "title": "", "description": "", "hashtags": [], "reason": ""}}]

CANDIDATES:
{cands}
"""


def _json_list(text):
    text = re.sub(r"```(?:json)?", "", text).strip()
    a, b = text.find("["), text.rfind("]")
    return json.loads(text[a:b + 1])


def _ask_list(ask, prompt, tries=3):
    """Ask the LLM for a JSON array; retry on empty / non-JSON replies and log what came back."""
    for k in range(1, tries + 1):
        raw = ask(prompt) or ""
        try:
            if "[" not in raw or "]" not in raw:
                raise ValueError("no JSON array in reply")
            return _json_list(raw)
        except Exception as e:
            print(f"   bad LLM reply (try {k}/{tries}): {e}; got {raw[:150]!r}")
    raise ValueError("LLM did not return a JSON array")


def _overlap(a, b):
    return a["start"] < b["end"] and a["end"] > b["start"]


def _snap_visual(c, cuts, dur, min_len, max_len):
    """No sentences to snap to: start on a nearby scene cut, keep length sane."""
    near = [t for t in cuts if abs(t - c["start"]) <= 2.0]
    if near:
        c["start"] = min(near, key=lambda t: abs(t - c["start"]))
    c["end"] = min(c["end"], c["start"] + max_len * 1.2)
    if c["end"] - c["start"] < min_len:
        c["end"] = min(dur, c["start"] + min_len) if dur else c["start"] + min_len
    return c


def find_clips(video, words, sentences, n, min_len, max_len, ask, snap, cache, chunk_fn, chunk_chars):
    sig = signals.analyze(video, words, cache)
    kind, dur = sig["kind"], sig["duration"]
    items = signals.fuse(sentences, sig)
    if not items:
        sys.exit("Nothing to analyse (no speech, no audio activity, no scene changes).")
    print(f"[3/5] Content type: {kind} ({sig['wps']} words/s, {len(sig['cuts'])} cuts). Finding candidates...")

    # ---- pass 1: finder ------------------------------------------------------
    want = max(8, n * 2)
    chunks = chunk_fn(items, chunk_chars)
    per = want if len(chunks) == 1 else max(3, -(-want // len(chunks)))
    cands = []
    for i, lines in enumerate(chunks, 1):
        prompt = FIND_PROMPT.format(kind=kind, hint=HINTS[kind], n=per, min_len=min_len,
                                    max_len=max_len, timeline="\n".join(lines))
        try:
            with usage_context(task="finder"):
                found = _ask_list(ask, prompt)
            for c in found:
                try:
                    c["start"], c["end"] = max(0.0, float(c["start"])), float(c["end"])
                    c["score"] = float(c.get("score", 50))
                except (KeyError, TypeError, ValueError):
                    continue
                if dur:
                    c["end"] = min(c["end"], dur)
                if c["end"] > c["start"]:
                    cands.append(c)
        except Exception as e:
            print(f"   chunk {i}/{len(chunks)} failed: {e}; skipping")
    cands.sort(key=lambda c: -c["score"])
    kept = []
    for c in cands:
        if not any(_overlap(c, k) for k in kept):
            kept.append(c)
    kept = kept[:max(want, 12)]
    if not kept:
        sys.exit("The LLM returned no usable candidates. Try a different model or length settings.")

    # ---- pass 2: Shorts critic ----------------------------------------------
    print(f"[3/5] Critic pass on {len(kept)} candidates...")
    lines = []
    for k, c in enumerate(kept, 1):
        c["id"] = k
        text = " ".join(s["text"] for s in sentences if s["end"] > c["start"] and s["start"] < c["end"])
        pk, _, cuts = signals.stats(sig, c["start"], c["end"])
        lines.append(f"{k}. [{c['start']:.1f}-{c['end']:.1f}] loud_peak={pk:.1f} cuts={cuts} | "
                     f"{text[:350] if text else '(no speech)'}")
    reviews = {}
    try:
        with usage_context(task="critic"):
            critic_results = _ask_list(ask, CRITIC_PROMPT.format(cands="\n".join(lines)))
        for r in critic_results:
            reviews[int(r["id"])] = r
    except Exception as e:
        print(f"   critic failed ({e}); using finder scores")

    out = []
    for c in kept:
        r = reviews.get(c["id"], {})
        if r:
            def g(key):
                try:
                    return max(0.0, min(10.0, float(r.get(key, 5))))
                except (TypeError, ValueError):
                    return 5.0
            c["score"] = round(10 * sum(W[k] * g(k) for k in W), 1)
        tags = [("#" + str(t).lstrip("#")).replace(" ", "") for t in (r.get("hashtags") or [])]
        if "#shorts" not in [t.lower() for t in tags]:
            tags.append("#shorts")
        c.update(title=str(r.get("title") or f"Clip {c['id']}")[:100],
                 description=str(r.get("description") or ""),
                 hashtags=tags[:8],
                 reason=str(r.get("reason") or c.get("why", "")),
                 kind=kind)

        # ---- snap to clean edges, then trim to the hook ------------------------
        if kind == "speech" and sentences:
            c = snap(c, sentences, min_len, max_len)
        else:
            c = _snap_visual(c, sig["cuts"], dur, min_len, max_len)
        try:
            h = float(r.get("hook_at", c["start"]))
        except (TypeError, ValueError):
            h = c["start"]
        if c["start"] + 0.5 < h <= c["start"] + 10 and c["end"] - h >= 15:
            if kind == "speech" and sentences:
                s = next((s for s in sentences if s["start"] <= h < s["end"]), None)
                h = s["start"] if s else h
            c["start"] = max(0.0, h - 0.2)
        out.append(c)

    out.sort(key=lambda c: -c["score"])
    picked = []
    for c in out:
        if not any(_overlap(c, p) for p in picked):
            picked.append(c)
        if len(picked) == n:
            break
    return picked
