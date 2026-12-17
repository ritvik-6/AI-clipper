"""Compatibility entry point; implementation lives in :mod:`aiclipper`."""

from aiclipper.cli import main
from aiclipper.config import CHUNK_CHARS, PROVIDERS, STAGES, load_env
from aiclipper.highlights import build_sentences, find_clips, snap_to_sentences
from aiclipper.llm import call_llm, call_llm_retry, parse_json_list
from aiclipper.media import get_video, load_audio, probe_duration, run_ytdlp
from aiclipper.pipeline import run_pipeline
from aiclipper.render import concat_clips, render_clip
from aiclipper.story import plan_story
from aiclipper.subtitles import ass_time, build_ass
from aiclipper.transcribe import transcribe
from aiclipper.usage import record_usage, usage_summary


if __name__ == "__main__":
    main()
