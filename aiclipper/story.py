"""Storyline planning for a finished set of clips."""

import json
import re

from .llm import call_llm_retry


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
        f"{clip['index']}. [{clip['start']:.0f}s-{clip['end']:.0f}s] {clip['title']} - {clip['reason']}"
        for clip in clips
    )
    raw = call_llm_retry(STORY_PROMPT.format(clips=lines), provider, model)
    raw = re.sub(r"```(?:json)?", "", raw).strip()
    data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    valid = {clip["index"] for clip in clips}
    order, seen = [], set()
    for index in data.get("order", []):
        try:
            index = int(index)
        except (TypeError, ValueError):
            continue
        if index in valid and index not in seen:
            order.append(index)
            seen.add(index)
    if not order:
        order = [clip["index"] for clip in clips]
    return {
        "title": str(data.get("title") or "Highlights")[:100],
        "description": str(data.get("description") or ""),
        "order": order,
    }
