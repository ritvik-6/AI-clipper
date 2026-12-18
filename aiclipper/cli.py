"""Command line interface for aiclipper."""

import argparse
import os
import shutil
import sys
from pathlib import Path

from .config import PROVIDERS
from .pipeline import run_pipeline


def main():
    parser = argparse.ArgumentParser(description="AI video clipper")
    parser.add_argument("source", help="video file path or URL")
    parser.add_argument("--clips", type=int, default=5, help="number of clips")
    parser.add_argument("--min", type=int, default=20, dest="min_len", help="min clip seconds (soft)")
    parser.add_argument("--max", type=int, default=45, dest="max_len", help="max clip seconds (soft)")
    parser.add_argument("--whisper", default="small", help="whisper model: tiny/base/small/medium/large-v3")
    parser.add_argument("--mode", choices=["blur", "crop"], default="blur",
                        help="blur = full video over blurred bg, crop = center crop")
    parser.add_argument("--provider", choices=list(PROVIDERS), default=os.environ.get("LLM_PROVIDER", "groq"),
                        help="LLM for picking highlights")
    parser.add_argument("--llm", default=os.environ.get("LLM_MODEL"), help="override the provider's default model name")
    parser.add_argument("--list-models", action="store_true", help="print the models your key can use for --provider, then exit")
    parser.add_argument("--out", default="out", help="output folder")
    parser.add_argument("--font", default="Arial")
    parser.add_argument("--no-upper", action="store_true", help="don't uppercase subtitles")
    args = parser.parse_args()
    if args.list_models:
        base_url, key_env, _ = PROVIDERS[args.provider]
        if args.provider == "anthropic":
            sys.exit("Use the Anthropic docs for model names.")
        from openai import OpenAI
        key = os.environ.get(key_env, "ollama") if key_env else "ollama"
        for model in sorted(OpenAI(base_url=base_url, api_key=key).models.list(), key=lambda item: item.id):
            print(model.id)
        return
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found. Install it and make sure it's on your PATH.")
    _, key_env, default_model = PROVIDERS[args.provider]
    if key_env and not os.environ.get(key_env):
        sys.exit(f"Set the {key_env} environment variable first.")
    run_pipeline(args.source, {"clips": args.clips, "min_len": args.min_len, "max_len": args.max_len,
                               "whisper": args.whisper, "mode": args.mode, "provider": args.provider,
                               "model": args.llm or default_model, "font": args.font,
                               "upper": not args.no_upper}, Path(args.out))
