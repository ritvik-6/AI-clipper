import json, os, queue, re, shutil, threading, time, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import clipper
from aiclipper.media import probe_duration

JOBS = Path(__file__).parent / "jobs"
JOBS.mkdir(exist_ok=True)
app = FastAPI()
app.mount("/files", StaticFiles(directory=JOBS), name="files")
Q = queue.Queue()
LOCK = threading.Lock()


def path(jid): return JOBS / jid / "job.json"

def save(j):
    j["updated"] = time.time()
    p = path(j["id"])
    if not p.parent.exists():      # job was deleted mid-run, don't crash
        return
    with LOCK:
        p.write_text(json.dumps(j))

def load(jid):
    try: return json.loads(path(jid).read_text())
    except Exception: raise HTTPException(404, "Job not found")

def upd(j, **kw):
    j.update(kw); save(j)

def bgr(hexcol):
    h = hexcol.lstrip("#")
    return "{\\c&H%s%s%s&}" % (h[4:6], h[2:4], h[0:2])

def clean(o):
    c = lambda v, a, b: max(a, min(b, int(v)))
    min_len = c(o.get("min_len", 20), 3, 120)
    max_len = max(c(o.get("max_len", 45), 5, 300), min_len)
    return {
        "clips": c(o.get("clips", 5), 1, 15),
        "min_len": min_len,
        "max_len": max_len,
        "whisper": o.get("whisper", "small"),
        "mode": o.get("mode", "blur") if o.get("mode") in ("blur", "crop") else "blur",
        "provider": o.get("provider") or "groq",
        "llm": o.get("llm") or "",
        "upper": bool(o.get("upper", True)),
        "highlight": o.get("highlight", "#FFD60A"),
        "font_size": c(o.get("font_size", 80), 40, 140),
    }

def model_for(o):
    return o["llm"] or os.getenv("LLM_MODEL") or clipper.PROVIDERS[o["provider"]][2]


def run(j):
    o, d = j["options"], JOBS / j["id"]
    out = d / "out"; out.mkdir(exist_ok=True)
    try:
        upd(j, status="running", error=None, clips=[], story=None, tokens=0, progress=0)
        if j["source_type"] == "url":
            upd(j, stage="download", message="Downloading video")
            video = clipper.get_video(j["url"], d)
        else:
            video = next(d.glob("src.*"))

        upd(j, stage="transcribe", progress=0, message="Transcribing speech")
        segments, words = clipper.transcribe(
            video, o["whisper"], out / "transcript.json",
            on_progress=lambda p: upd(j, progress=p))
        import signals
        upd(j, duration=probe_duration(video))

        upd(j, stage="analyze", progress=0, message="Finding the best moments")
        t0 = clipper.usage_summary()["total"]
        picks = clipper.find_clips(video, words, o["clips"], o["min_len"], o["max_len"],
                                   o["provider"], model_for(o), out)
        upd(j, tokens=clipper.usage_summary()["total"] - t0)

        upd(j, stage="render", progress=0, message="Cutting and captioning")

        def make(i, c):
            ass, name = f"clip_{i:02d}.ass", f"clip_{i:02d}.mp4"
            clipper.build_ass(words, c["start"], c["end"], out / ass, "Arial",
                              o["font_size"], 3, o["upper"], highlight=bgr(o["highlight"]))
            clipper.render_clip(video, c, ass, name, out, o["mode"])
            return {"index": i, "title": c.get("title", f"Clip {i}"),
                    "reason": c.get("reason", ""), "score": c.get("score"),
                    "description": c.get("description", ""), "hashtags": c.get("hashtags", []),
                    "start": c["start"], "end": c["end"],
                    "file": f"/files/{j['id']}/out/{name}"}

        res = []
        with ThreadPoolExecutor(max_workers=3) as ex:
            futs = [ex.submit(make, i, c) for i, c in enumerate(picks, 1)]
            for n, f in enumerate(futs, 1):
                res.append(f.result())
                upd(j, progress=n / len(picks), clips=sorted(res, key=lambda r: r["index"]))
        upd(j, status="done", message="Done")
    except (Exception, SystemExit) as e:
        msg = str(e)
        if "API_KEY" in msg.upper() or "401" in msg:
            msg = "Check your API key in .env and restart the server. " + msg
        if "ffmpeg" in msg.lower():
            msg = "ffmpeg isn't on PATH. " + msg
        upd(j, status="error", error=msg)


def worker():
    while True:
        jid = Q.get()
        try:
            run(load(jid))
        except BaseException as e:
            print(f"worker error on {jid}: {e}")
        finally:
            Q.task_done()

threading.Thread(target=worker, daemon=True).start()

for p in JOBS.glob("*/job.json"):  # recover from restart
    j = json.loads(p.read_text())
    if j["status"] in ("queued", "running"):
        j["status"], j["error"] = "error", "Server restarted mid-run. Hit Retry."
        save(j)


@app.get("/api/config")
def config():
    return {"provider": os.getenv("LLM_PROVIDER", "groq"), "llm": os.getenv("LLM_MODEL", ""),
            "groq_key": bool(os.getenv("GROQ_API_KEY")),
            "keys": {p: (not v[1]) or bool(os.getenv(v[1])) for p, v in clipper.PROVIDERS.items()}, "ffmpeg": bool(shutil.which("ffmpeg"))}

@app.get("/api/usage")
def usage():
    return clipper.usage_summary()

@app.get("/api/jobs")
def jobs():
    js = [json.loads(p.read_text()) for p in JOBS.glob("*/job.json")]
    return sorted(js, key=lambda j: -j["created"])

@app.get("/api/jobs/{jid}")
def one(jid): return load(jid)

@app.post("/api/jobs")
async def create(file: UploadFile = File(None), url: str = Form(""), options: str = Form("{}")):
    if not file and not url.strip(): raise HTTPException(400, "Add a file or a link.")
    jid = uuid.uuid4().hex[:10]
    d = JOBS / jid; d.mkdir()
    if file:
        with open(d / ("src" + Path(file.filename).suffix), "wb") as f:
            shutil.copyfileobj(file.file, f)
    j = {"id": jid, "name": file.filename if file else url.strip(),
         "source_type": "file" if file else "url", "url": url.strip(), "status": "queued",
         "stage": "download" if not file else "transcribe", "progress": 0, "message": "Queued",
         "created": time.time(), "options": clean(json.loads(options)),
         "duration": 0, "error": None, "clips": [], "story": None, "tokens": 0}
    save(j); Q.put(jid)
    return j

@app.post("/api/jobs/{jid}/retry")
def retry(jid: str, options: dict | None = Body(None)):
    j = load(jid)
    if options:
        j["options"] = clean({**j["options"], **options})
    upd(j, status="queued", message="Queued", clips=[], story=None, error=None)
    Q.put(jid)
    return j

@app.delete("/api/jobs/{jid}")
def delete(jid: str):
    shutil.rmtree(JOBS / jid, ignore_errors=True)
    return {"ok": True}

@app.get("/api/jobs/{jid}/clips/{n}/download")
def download(jid: str, n: int):
    c = next((c for c in load(jid)["clips"] if c["index"] == n), None)
    if not c: raise HTTPException(404, "No such clip")
    title = re.sub(r"[^\w\- ]", "", c["title"]).strip() or f"clip_{n}"
    return FileResponse(JOBS / jid / "out" / f"clip_{n:02d}.mp4", filename=f"{title}.mp4")

@app.post("/api/jobs/{jid}/story")
def story(jid: str):
    j = load(jid)
    if j["status"] != "done" or len(j["clips"]) < 2:
        raise HTTPException(400, "Need a finished job with at least 2 clips.")
    out = JOBS / jid / "out"
    try:
        plan = clipper.plan_story(j["clips"], j["options"]["provider"], model_for(j["options"]))
        files = [f"clip_{k:02d}.mp4" for k in plan["order"]]
        clipper.concat_clips(files, "story.mp4", out)
    except Exception as e:
        raise HTTPException(500, f"Storyline failed: {e}")
    upd(j, story={**plan, "file": f"/files/{jid}/out/story.mp4"})
    return j

@app.get("/api/jobs/{jid}/story/download")
def story_download(jid: str):
    s = load(jid).get("story")
    if not s: raise HTTPException(404, "No storyline yet")
    title = re.sub(r"[^\w\- ]", "", s["title"]).strip() or "story"
    return FileResponse(JOBS / jid / "out" / "story.mp4", filename=f"{title}.mp4")
