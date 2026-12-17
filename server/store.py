"""JSON job persistence, isolated behind a small replaceable store API."""

import json
import shutil
import threading
import time
from pathlib import Path


JOBS = Path(__file__).resolve().parent.parent / "jobs"
JOBS.mkdir(exist_ok=True)
_LOCK = threading.Lock()


def job_dir(job_id):
    return JOBS / job_id


def output_dir(job_id):
    return job_dir(job_id) / "out"


def source_files(job_id):
    return list(job_dir(job_id).glob("src.*"))


def clip_file(job_id, index):
    return output_dir(job_id) / f"clip_{index:02d}.mp4"


def _job_path(job_id):
    return job_dir(job_id) / "job.json"


def create(job):
    job_dir(job["id"]).mkdir(parents=True, exist_ok=True)
    save(job)
    return job


def save(job):
    job["updated"] = time.time()
    path = _job_path(job["id"])
    if not path.parent.exists():
        return
    with _LOCK:
        path.write_text(json.dumps(job), encoding="utf-8")


def get(job_id):
    try:
        return json.loads(_job_path(job_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def list():
    jobs = []
    for path in JOBS.glob("*/job.json"):
        try:
            jobs.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return sorted(jobs, key=lambda job: -job["created"])


def update(job, **fields):
    job.update(fields)
    save(job)
    return job


def delete_job(job_id):
    shutil.rmtree(job_dir(job_id), ignore_errors=True)


def delete_clip(job_id, index):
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
