"""Word-level speech transcription with a JSON cache."""

import json
import os
import subprocess
from pathlib import Path

from .media import load_audio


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
        for word in seg.words or []:
            words.append({"start": word.start, "end": word.end, "word": word.word.strip()})
        print(f"   ...{seg.end:7.1f}s / {info.duration:.0f}s", end="\r")
    print()

    cache.write_text(
        json.dumps({"segments": segments, "words": words}, ensure_ascii=False),
        encoding="utf-8",
    )
    return segments, words
