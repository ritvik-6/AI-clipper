"""Token usage accounting for calls made by this application."""

import json
import os
import threading
import time

from .config import PROJECT_ROOT


USAGE_FILE = PROJECT_ROOT / "usage.json"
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
        usage = _load_usage()
        usage["prompt"] += p
        usage["completion"] += c
        usage["total"] += p + c
        usage["calls"] += 1
        usage["days"][_today()] = usage["days"].get(_today(), 0) + p + c
        USAGE_FILE.write_text(json.dumps(usage), encoding="utf-8")


def usage_summary():
    usage = _load_usage()
    today = usage["days"].get(_today(), 0)
    try:
        limit = int(os.environ.get("DAILY_TOKEN_LIMIT", "0") or 0)
    except ValueError:
        limit = 0
    return {
        "total": usage["total"], "prompt": usage["prompt"], "completion": usage["completion"],
        "calls": usage["calls"], "today": today, "daily_limit": limit,
        "remaining": max(0, limit - today) if limit else None,
    }
