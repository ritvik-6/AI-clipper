"""Application configuration and environment loading."""

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_env(path=".env"):
    """Load KEY=value lines from the project .env without overriding the process environment."""
    env_path = PROJECT_ROOT / path
    if not env_path.exists():
        env_path = Path(path)
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env()

PROVIDERS = {
    # name: (base_url, api-key env var, default model)
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY", "openai/gpt-oss-120b"),
    "ollama": ("http://localhost:11434/v1", None, "llama3.1:8b"),
    "anthropic": (None, "ANTHROPIC_API_KEY", "claude-sonnet-4-6"),
}
CHUNK_CHARS = {"groq": 12000, "ollama": 6000, "anthropic": 80000}

STAGE_DOWNLOAD = "download"
STAGE_TRANSCRIBE = "transcribe"
STAGE_ANALYZE = "analyze"
STAGE_RENDER = "render"
STAGES = (STAGE_DOWNLOAD, STAGE_TRANSCRIBE, STAGE_ANALYZE, STAGE_RENDER)
