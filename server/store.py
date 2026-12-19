"""SQLite job persistence behind the store interface."""

import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
JOBS = PROJECT_ROOT / "jobs"
DB_PATH = PROJECT_ROOT / "jobs.sqlite3"
JOBS.mkdir(exist_ok=True)
_LOCK = threading.RLock()
_IN_USE = {}
RETENTION_DAYS = (7, 30, 90)


@contextmanager
def _connect():
    connection = sqlite3.connect(DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _initialize():
    legacy_files = []
    with _LOCK, _connect() as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS jobs ("
            "id TEXT PRIMARY KEY, created REAL NOT NULL, updated REAL NOT NULL, payload TEXT NOT NULL)"
        )
        connection.execute("CREATE INDEX IF NOT EXISTS jobs_created_idx ON jobs(created DESC)")
        connection.execute("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        # One-time import of jobs created by the previous JSON-file store.
        for path in JOBS.glob("*/job.json"):
            try:
                job = json.loads(path.read_text(encoding="utf-8"))
                if (not isinstance(job, dict) or "id" not in job or "created" not in job
                        or path.parent.name != job["id"]):
                    continue
                updated = float(job.get("updated", job["created"]))
                connection.execute(
                    "INSERT OR IGNORE INTO jobs(id, created, updated, payload) VALUES (?, ?, ?, ?)",
                    (job["id"], float(job["created"]), updated, json.dumps(job)),
                )
                legacy_files.append(path)
            except (OSError, ValueError, TypeError):
                continue
    # The DB commit succeeded, so remove the old copies and keep the videos alone.
    for path in legacy_files:
        path.unlink(missing_ok=True)


_initialize()


def job_dir(job_id):
    return JOBS / job_id


def output_dir(job_id):
    return job_dir(job_id) / "out"


def source_files(job_id):
    return [path for path in job_dir(job_id).glob("src.*")]


def clip_file(job_id, index):
    return output_dir(job_id) / f"clip_{index:02d}.mp4"


def create(job):
    job_dir(job["id"]).mkdir(parents=True, exist_ok=True)
    save(job)
    return job


def save(job):
    job["updated"] = time.time()
    with _LOCK:
        # A worker may finish after its job was deleted. Do not recreate it.
        if not job_dir(job["id"]).exists():
            return
        with _connect() as connection:
            connection.execute(
                "INSERT INTO jobs(id, created, updated, payload) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET created=excluded.created, "
                "updated=excluded.updated, payload=excluded.payload",
                (job["id"], float(job["created"]), job["updated"], json.dumps(job)),
            )


def get(job_id):
    with _LOCK, _connect() as connection:
        row = connection.execute("SELECT payload FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return json.loads(row["payload"]) if row else None


def list():
    with _LOCK, _connect() as connection:
        rows = connection.execute("SELECT payload FROM jobs ORDER BY created DESC").fetchall()
    return [json.loads(row["payload"]) for row in rows]


def update(job, **fields):
    job.update(fields)
    save(job)
    return job


def delete_job(job_id):
    from aiclipper.usage import delete_job_usage

    with _LOCK:
        directory = job_dir(job_id)
        if directory.resolve().parent != JOBS.resolve() or directory.is_symlink():
            raise ValueError("Invalid job folder")
        if directory.exists():
            shutil.rmtree(directory)
        with _connect() as connection:
            connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        delete_job_usage(job_id)


@contextmanager
def job_lock():
    with _LOCK:
        yield


@contextmanager
def hold_job(job_id):
    with _LOCK:
        job = get(job_id)
        if job is not None:
            _IN_USE[job_id] = _IN_USE.get(job_id, 0) + 1
    try:
        yield job
    finally:
        if job is not None:
            with _LOCK:
                _IN_USE[job_id] -= 1
                if not _IN_USE[job_id]:
                    del _IN_USE[job_id]


def setting(key, default=None):
    with _LOCK, _connect() as connection:
        row = connection.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(key, value):
    with _LOCK, _connect() as connection:
        connection.execute("INSERT INTO app_settings(key, value) VALUES (?, ?) "
                           "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))


def folder_bytes(job_id):
    directory = job_dir(job_id)
    total = 0
    if directory.resolve().parent != JOBS.resolve() or directory.is_symlink():
        return 0
    for root, _, files in os.walk(directory, followlinks=False):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


def _expired(job, days, now):
    finished = job.get("completed_at") or job.get("updated") or job.get("created")
    return (job.get("status") == "done" and job["id"] not in _IN_USE and finished is not None
            and float(finished) <= now - days * 86400)


def storage_summary(days):
    with _LOCK:
        jobs = list()
        now = time.time()
        sizes = [(job, folder_bytes(job["id"])) for job in jobs]
        return {"retention_days": setting("retention_days"), "last_cleanup": setting("last_cleanup"),
                "total_bytes": sum(size for _, size in sizes),
                "eligible_jobs": sum(1 for job, _ in sizes if _expired(job, days, now)),
                "eligible_bytes": sum(size for job, size in sizes if _expired(job, days, now))}


def cleanup_expired():
    with _LOCK:
        days = setting("retention_days")
        if days not in RETENTION_DAYS:
            return
        now = time.time()
        removed, freed, failed = 0, 0, 0
        for job in list():
            if not _expired(job, days, now):
                continue
            size = folder_bytes(job["id"])
            try:
                delete_job(job["id"])
            except (OSError, ValueError) as error:
                failed += 1
                print(f"Storage cleanup could not remove {job['id']}: {error}")
                continue
            removed += 1
            freed += size
        set_setting("last_cleanup", {"at": now, "removed": removed, "bytes": freed, "failed": failed})


def delete_clip(job_id, index):
    with _LOCK:
        clip_file(job_id, index).unlink(missing_ok=True)
        job = get(job_id)
        if job is not None:
            job["clips"] = [clip for clip in job.get("clips", []) if clip.get("index") != index]
            save(job)
    return job


def recover_interrupted():
    for job in list():
        if job.get("status") in ("queued", "running"):
            update(job, status="error", error="Server restarted mid-run. Hit Retry.")
