"""SQLite job persistence behind the store interface."""

import json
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
        with _connect() as connection:
            connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        delete_job_usage(job_id)
        shutil.rmtree(job_dir(job_id), ignore_errors=True)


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
