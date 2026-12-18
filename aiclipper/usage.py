"""Token usage accounting for calls made by this application."""

import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar

from .config import PROJECT_ROOT


USAGE_FILE = PROJECT_ROOT / "usage.json"
USAGE_DB = PROJECT_ROOT / "jobs.sqlite3"
_USAGE_LOCK = threading.Lock()
_USAGE_CONTEXT = ContextVar("aiclipper_usage_context", default={"job_id": None, "task": "other"})


@contextmanager
def _connect():
    connection = sqlite3.connect(USAGE_DB, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _ensure_event_table():
    with _connect() as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS usage_events ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT, task TEXT NOT NULL, "
            "provider TEXT NOT NULL, model TEXT NOT NULL, prompt_tokens INTEGER NOT NULL, "
            "completion_tokens INTEGER NOT NULL, created_at REAL NOT NULL)"
        )
        connection.execute("CREATE INDEX IF NOT EXISTS usage_job_idx ON usage_events(job_id)")
        connection.execute("CREATE INDEX IF NOT EXISTS usage_created_idx ON usage_events(created_at)")


_ensure_event_table()


@contextmanager
def usage_context(job_id=None, task=None):
    """Attach job/task labels to LLM usage events within this execution context."""
    current = dict(_USAGE_CONTEXT.get())
    if job_id is not None:
        current["job_id"] = str(job_id)
    if task is not None:
        current["task"] = task
    token = _USAGE_CONTEXT.set(current)
    try:
        yield
    finally:
        _USAGE_CONTEXT.reset(token)


def _today():
    return time.strftime("%Y-%m-%d", time.gmtime())  # UTC day


def _load_usage():
    try:
        return json.loads(USAGE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {"total": 0, "prompt": 0, "completion": 0, "calls": 0, "days": {}}


def record_usage(prompt_tokens, completion_tokens, provider="unknown", model="unknown"):
    p, c = int(prompt_tokens or 0), int(completion_tokens or 0)
    with _USAGE_LOCK:
        usage = _load_usage()
        usage["prompt"] += p
        usage["completion"] += c
        usage["total"] += p + c
        usage["calls"] += 1
        usage["days"][_today()] = usage["days"].get(_today(), 0) + p + c
        USAGE_FILE.write_text(json.dumps(usage), encoding="utf-8")
        context = _USAGE_CONTEXT.get()
        with _connect() as connection:
            connection.execute(
                "INSERT INTO usage_events(job_id, task, provider, model, prompt_tokens, "
                "completion_tokens, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (context.get("job_id"), context.get("task", "other"), str(provider), str(model),
                 p, c, time.time()),
            )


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


def delete_job_usage(job_id):
    with _connect() as connection:
        connection.execute("DELETE FROM usage_events WHERE job_id = ?", (str(job_id),))


def analytics_summary(days=30, jobs=None):
    """Combine lifetime counters, daily history, saved job totals, and detailed call events."""
    now = time.time()
    days = None if days is None or int(days) == 0 else int(days)
    since = None if days is None else now - days * 86400
    sql = (
        "SELECT job_id, task, provider, model, prompt_tokens, completion_tokens, created_at "
        "FROM usage_events WHERE job_id IS NOT NULL"
    )
    params = ()
    if since is not None:
        sql += " AND created_at >= ?"
        params = (since,)
    sql += " ORDER BY created_at"
    with _connect() as connection:
        rows = connection.execute(sql, params).fetchall()

    def bucket():
        return {"input_tokens": 0, "output_tokens": 0, "tokens": 0, "calls": 0}

    daily, tasks, models, videos = {}, {}, {}, {}
    names = {str(job["id"]): job for job in (jobs or [])}
    for row in rows:
        prompt_tokens = int(row["prompt_tokens"])
        completion_tokens = int(row["completion_tokens"])
        total = prompt_tokens + completion_tokens
        task = row["task"] or "other"
        model_key = (row["provider"], row["model"])
        day = time.strftime("%Y-%m-%d", time.gmtime(row["created_at"]))
        for target in (daily.setdefault(day, {**bucket(), "date": day}),
                       tasks.setdefault(task, {**bucket(), "task": task}),
                       models.setdefault(model_key, {**bucket(), "provider": model_key[0], "model": model_key[1]}),
                       videos.setdefault(row["job_id"], {**bucket(), "job_id": row["job_id"], "tasks": {}})):
            target["input_tokens"] += prompt_tokens
            target["output_tokens"] += completion_tokens
            target["tokens"] += total
            target["calls"] += 1
        videos[row["job_id"]]["tasks"].setdefault(task, 0)
        videos[row["job_id"]]["tasks"][task] += total

    def with_credits(item):
        return {**item, "credits": round(item["tokens"] / 100, 2)}

    # usage.json already contains lifetime and per-day totals from before detailed events existed.
    legacy = _load_usage()
    first_day = (time.strftime("%Y-%m-%d", time.gmtime(since)) if since is not None else None)
    historical_days = {
        day: int(tokens or 0) for day, tokens in legacy.get("days", {}).items()
        if first_day is None or day >= first_day
    }
    for day, tokens in historical_days.items():
        daily.setdefault(day, {**bucket(), "date": day})["tokens"] = tokens
    monthly = {}
    for day, tokens in historical_days.items():
        month = day[:7]
        monthly[month] = monthly.get(month, 0) + tokens

    video_rows = []
    for job_id, job in names.items():
        if since is not None and float(job.get("created") or 0) < since and job_id not in videos:
            continue
        detailed = videos.get(job_id, {**bucket(), "job_id": job_id, "tasks": {}})
        old_job_total = int(job.get("tokens") or 0) if since is None or float(job.get("created") or 0) >= since else 0
        task_totals = detailed["tasks"]
        top_task = max(task_totals, key=task_totals.get) if task_totals else "historical"
        total_tokens = max(old_job_total, detailed["tokens"])
        runs = job.get("runs") or []
        if not runs and job.get("clips") and job.get("status") in ("done", "error"):
            runs = [{"started_at": job.get("created"), "status": job.get("status"),
                     "processing_seconds": job.get("processing_seconds"), "stage_seconds": {},
                     "clips": [{key: clip.get(key) for key in ("index", "title", "render_seconds")}
                               for clip in job["clips"]]}]
        video_rows.append(with_credits({**detailed, "tokens": total_tokens,
                                        "name": job.get("name", "Untitled project"),
                                        "created": job.get("created"), "top_task": top_task,
                                        "processing_seconds": job.get("processing_seconds"),
                                        "clip_count": len(job.get("clips") or []),
                                        "runs": runs}))

    today_tokens = int(legacy.get("days", {}).get(_today(), 0))
    lifetime = {
        "input_tokens": int(legacy.get("prompt", 0)),
        "output_tokens": int(legacy.get("completion", 0)),
        "tokens": int(legacy.get("total", 0)),
        "calls": int(legacy.get("calls", 0)),
        "today_tokens": today_tokens,
        "today_credits": round(today_tokens / 100, 2),
    }
    return {
        "credit_rule": "100 tokens = 1 credit",
        "range_days": days,
        "summary": with_credits(lifetime),
        "daily": [with_credits(item) for item in sorted(daily.values(), key=lambda item: item["date"])],
        "monthly": [{"date": month, "tokens": tokens, "credits": round(tokens / 100, 2)}
                    for month, tokens in sorted(monthly.items())],
        "tasks": [with_credits(item) for item in sorted(tasks.values(), key=lambda item: -item["tokens"])],
        "models": [with_credits(item) for item in sorted(models.values(), key=lambda item: -item["tokens"])],
        "videos": sorted(video_rows, key=lambda item: -item["tokens"]),
    }
