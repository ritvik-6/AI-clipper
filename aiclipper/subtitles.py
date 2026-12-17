"""ASS subtitle generation with active-word highlighting."""

from pathlib import Path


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
              font="Arial", size=84, words_per_chunk=3, upper=True, highlight=None,
              silence_gap=0.45):
    """Write ASS events, ending captions at long word-timing gaps."""
    selected = [word for word in words
                if word["start"] >= clip_start - 0.05 and word["end"] <= clip_end + 0.05]
    lines = [ASS_HEADER.format(font=font, size=size, outline=6, margin_v=520)]

    chunks = []
    for word in selected:
        if (not chunks or len(chunks[-1]) >= words_per_chunk
                or word["start"] - chunks[-1][-1]["end"] > silence_gap):
            chunks.append([])
        chunks[-1].append(word)

    word_index = 0
    for chunk in chunks:
        labels = [(word["word"].upper() if upper else word["word"])
                  .replace("{", "(").replace("}", ")") for word in chunk]
        for index, word in enumerate(chunk):
            start = word["start"] - clip_start
            global_next = selected[word_index + 1] if word_index + 1 < len(selected) else None
            if global_next is not None:
                gap = global_next["start"] - word["end"]
                end_abs = (global_next["start"] if gap <= silence_gap
                           else min(global_next["start"], word["end"] + 0.08))
            else:
                end_abs = word["end"] + 0.08
            end = max(end_abs - clip_start, start + 0.05)
            parts = []
            for label_index, label in enumerate(labels):
                parts.append(((highlight or HIGHLIGHT) if label_index == index else NORMAL) + label)
            lines.append(
                f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Default,,0,0,0,,{' '.join(parts)}"
            )
            word_index += 1
    path.write_text("\n".join(lines), encoding="utf-8")
