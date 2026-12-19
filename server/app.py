"""FastAPI routes; persistence and background work are delegated to modules."""

import json
import os
import re
import shutil
import uuid
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from aiclipper.config import PROVIDERS
from aiclipper.media import probe_duration
from aiclipper.story import plan_story
from aiclipper.render import concat_clips
from aiclipper.usage import analytics_summary, usage_context, usage_summary
from . import cleanup, store, worker


app = FastAPI()
app.mount("/files", StaticFiles(directory=store.JOBS), name="files")


def bgr(hexcol):
    value = hexcol.lstrip("#")
    return "{\\c&H%s%s%s&}" % (value[4:6], value[2:4], value[0:2])


def clean(options):
    clamp = lambda value, low, high: max(low, min(high, int(value)))
    min_len = clamp(options.get("min_len", 20), 3, 120)
    max_len = max(clamp(options.get("max_len", 45), 5, 300), min_len)
    return {"clips": clamp(options.get("clips", 5), 1, 15), "min_len": min_len,
            "max_len": max_len, "whisper": options.get("whisper", "small"),
            "mode": options.get("mode", "blur") if options.get("mode") in ("blur", "crop") else "blur",
            "provider": options.get("provider") or "groq", "llm": options.get("llm") or "",
            "upper": bool(options.get("upper", True)), "highlight": options.get("highlight", "#FFD60A"),
            "font_size": clamp(options.get("font_size", 80), 40, 140)}


def model_for(options):
    return options["llm"] or os.getenv("LLM_MODEL") or PROVIDERS[options["provider"]][2]


def get_job(job_id):
    job = store.get(job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


@app.on_event("startup")
def startup():
    worker.start()
    cleanup.start()


@app.on_event("shutdown")
def shutdown():
    cleanup.stop()


@app.get("/api/config")
def config():
    return {"provider": os.getenv("LLM_PROVIDER", "groq"), "llm": os.getenv("LLM_MODEL", ""),
            "groq_key": bool(os.getenv("GROQ_API_KEY")),
            "keys": {provider: (not value[1]) or bool(os.getenv(value[1]))
                     for provider, value in PROVIDERS.items()},
            "ffmpeg": bool(shutil.which("ffmpeg"))}


@app.get("/api/usage")
def usage():
    return usage_summary()


@app.get("/api/analytics")
def analytics(days: int = 30):
    if days not in (0, 7, 30, 90, 365):
        raise HTTPException(400, "Choose all time, 7, 30, 90, or 365 days.")
    return analytics_summary(days, store.list())


@app.get("/api/storage")
def storage(days: int = 30):
    if days not in store.RETENTION_DAYS:
        raise HTTPException(400, "Choose 7, 30, or 90 days.")
    return {**store.storage_summary(days), "preview_days": days}


@app.put("/api/storage")
def storage_settings(retention_days: int | None = Body(..., embed=True)):
    if retention_days is not None and retention_days not in store.RETENTION_DAYS:
        raise HTTPException(400, "Choose 7, 30, or 90 days.")
    store.set_setting("retention_days", retention_days)
    cleanup.wake()
    return {"retention_days": retention_days}


@app.get("/api/jobs")
def jobs():
    return store.list()


@app.get("/api/jobs/{jid}")
def one(jid):
    return get_job(jid)


@app.post("/api/jobs")
def create(file: UploadFile = File(None), url: str = Form(""), options: str = Form("{}")):
    if not file and not url.strip():
        raise HTTPException(400, "Add a file or a link.")
    job_id = uuid.uuid4().hex[:10]
    directory = store.job_dir(job_id)
    directory.mkdir(parents=True, exist_ok=True)
    if file:
        with open(directory / ("src" + (Path(file.filename).suffix or ".bin")), "wb") as output:
            shutil.copyfileobj(file.file, output, length=1024 * 1024)
    return queue_job(job_id, file.filename if file else url.strip(), "file" if file else "url", url, options)


def queue_job(job_id, name, source_type, url, options):
    job = {"id": job_id, "name": name, "source_type": source_type, "url": url.strip(), "status": "queued",
           "stage": "download" if source_type == "url" else "transcribe", "progress": 0, "message": "Queued",
           "created": __import__("time").time(), "options": clean(json.loads(options)),
           "duration": 0, "error": None, "clips": [], "story": None, "tokens": 0}
    store.create(job)
    worker.enqueue(job_id)
    return job


@app.post("/api/jobs/upload")
async def upload(request: Request, filename: str, options: str = "{}"):
    # Stream directly to the job folder, avoiding a second copy of large uploads.
    clean(json.loads(options))
    job_id = uuid.uuid4().hex[:10]
    directory = store.job_dir(job_id)
    directory.mkdir(parents=True, exist_ok=True)
    source = directory / ("src" + (Path(filename).suffix or ".bin"))
    try:
        with source.open("wb") as output:
            async for chunk in request.stream():
                if chunk:
                    await run_in_threadpool(output.write, chunk)
        return await run_in_threadpool(queue_job, job_id, filename, "file", "", options)
    except BaseException:
        source.unlink(missing_ok=True)
        try:
            directory.rmdir()
        except OSError:
            pass
        raise


@app.post("/api/jobs/{jid}/retry")
def retry(jid: str, options: dict | None = Body(None)):
    with store.job_lock():
        return retry_locked(jid, options)


def retry_locked(jid, options):
    job = get_job(jid)
    if not job.get("runs") and job.get("clips"):
        job["runs"] = [{"started_at": job.get("created"), "status": job.get("status"),
                        "processing_seconds": job.get("processing_seconds"), "stage_seconds": {},
                        "clips": [{key: clip.get(key) for key in ("index", "title", "render_seconds")}
                                  for clip in job["clips"]]}]
    if options:
        job["options"] = clean({**job["options"], **options})
    store.update(job, status="queued", message="Queued", clips=[], story=None, error=None)
    worker.enqueue(jid)
    return job


@app.delete("/api/jobs/{jid}")
def delete(jid: str):
    store.delete_job(jid)
    return {"ok": True}


@app.get("/api/jobs/{jid}/clips/{n}/download")
def download(jid: str, n: int):
    clip = next((item for item in get_job(jid)["clips"] if item["index"] == n), None)
    if not clip:
        raise HTTPException(404, "No such clip")
    title = re.sub(r"[^\w\- ]", "", clip["title"]).strip() or f"clip_{n}"
    return FileResponse(store.clip_file(jid, n), filename=f"{title}.mp4")


@app.post("/api/jobs/{jid}/story")
def story(jid: str):
    with store.hold_job(jid) as job:
        if job is None:
            raise HTTPException(404, "Job not found")
        return make_story(jid, job)


def make_story(jid, job):
    if job["status"] != "done" or len(job["clips"]) < 2:
        raise HTTPException(400, "Need a finished job with at least 2 clips.")
    output = store.output_dir(jid)
    try:
        with usage_context(job_id=jid, task="story"):
            plan = plan_story(job["clips"], job["options"]["provider"], model_for(job["options"]))
        files = [f"clip_{index:02d}.mp4" for index in plan["order"]]
        concat_clips(files, "story.mp4", output)
    except Exception as error:
        raise HTTPException(500, f"Storyline failed: {error}")
    store.update(job, story={**plan, "file": f"/files/{jid}/out/story.mp4"})
    return job


@app.get("/api/jobs/{jid}/story/download")
def story_download(jid: str):
    story_data = get_job(jid).get("story")
    if not story_data:
        raise HTTPException(404, "No storyline yet")
    title = re.sub(r"[^\w\- ]", "", story_data["title"]).strip() or "story"
    return FileResponse(store.output_dir(jid) / "story.mp4", filename=f"{title}.mp4")
