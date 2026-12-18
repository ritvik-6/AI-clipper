"""Background job queue and pipeline worker."""

import queue
import threading

from aiclipper.config import PROVIDERS
from aiclipper.pipeline import run_pipeline
from aiclipper.usage import usage_summary
from . import store


QUEUE = queue.Queue()


def enqueue(job_id):
    QUEUE.put(job_id)


def run(job):
    options = job["options"]
    store.update(job, status="running", error=None, clips=[], story=None, tokens=0, progress=0)
    provider = options["provider"]
    options["model"] = options.get("llm") or PROVIDERS[provider][2]
    before = usage_summary()["total"]
    source = job["url"] if job["source_type"] == "url" else store.source_files(job["id"])[0]
    def progress(fields):
        values = dict(fields)
        if "clips" in values:
            values["clips"] = sorted(values["clips"], key=lambda clip: clip["index"])
        store.update(job, **values)
    try:
        result = run_pipeline(source, options, store.output_dir(job["id"]),
                              source_dir=store.job_dir(job["id"]), on_progress=progress,
                              render_workers=3, file_url_prefix=f"/files/{job['id']}/out",
                              usage_job_id=job["id"])
        store.update(job, status="done", message="Done", duration=result["duration"],
                     clips=result["clips"], tokens=usage_summary()["total"] - before)
    except (Exception, SystemExit) as error:
        message = str(error)
        if "API_KEY" in message.upper() or "401" in message:
            message = "Check your API key in .env and restart the server. " + message
        if "ffmpeg" in message.lower():
            message = "ffmpeg isn't on PATH. " + message
        store.update(job, status="error", error=message)


def _work():
    while True:
        job_id = QUEUE.get()
        try:
            job = store.get(job_id)
            if job:
                run(job)
        except BaseException as error:
            print(f"worker error on {job_id}: {error}")
        finally:
            QUEUE.task_done()


def start():
    if not getattr(start, "started", False):
        store.recover_interrupted()
        threading.Thread(target=_work, daemon=True).start()
        start.started = True
