import json, os, queue, re, shutil, threading, time, uuid
from pathlib import Path
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import clipper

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
    return {
        "clips": c(o.get("clips", 5), 1, 15),
        "min_len": c(o.get("min_len", 25), 10, 120),
        "max_len": c(o.get("max_len", 60), 15, 180),
        "whisper": o.get("whisper", "small"),
        "mode": o.get("mode", "blur") if o.get("mode") in ("blur", "crop") else "blur",
        "provider": o.get("provider") or "groq",
        "llm": o.get("llm") or "",
        "upper": bool(o.get("upper", True)),
        "highlight": o.get("highlight", "#FFD60A"),
        "font_size": c(o.get("font_size", 80), 40, 140),
    }


def run(j):
    o, d = j["options"], JOBS / j["id"]
    out = d / "out"; out.mkdir(exist_ok=True)
    try:
        upd(j, status="running", error=None, clips=[], progress=0)
        if j["source_type"] == "url":
            upd(j, stage="download", message="Downloading video")
            video = clipper.get_video(j["url"], d)
        else:
            video = next(d.glob("src.*"))

        upd(j, stage="transcribe", progress=0, message="Transcribing speech")
        segments, words = clipper.transcribe(
            video, o["whisper"], out / "transcript.json",
            on_progress=lambda p: upd(j, progress=p))
        if not words:
            raise RuntimeError("No speech detected.")
        upd(j, duration=words[-1]["end"])

        upd(j, stage="analyze", progress=0, message="Finding the best moments")
        provider = o["provider"]
        model = o["llm"] or os.getenv("LLM_MODEL") or clipper.PROVIDERS[provider][2]
        picks = clipper.pick_highlights(segments, o["clips"], o["min_len"], o["max_len"],
                                        provider, model)

        upd(j, stage="render", progress=0, message="Cutting and captioning")
        res = []
        for i, c in enumerate(picks, 1):
            c = clipper.snap_to_words(c, words, o["max_len"])
            ass, name = f"clip_{i:02d}.ass", f"clip_{i:02d}.mp4"
            clipper.build_ass(words, c["start"], c["end"], out / ass, "Arial",
                              o["font_size"], 3, o["upper"], highlight=bgr(o["highlight"]))
            clipper.render_clip(video, c, ass, name, out, o["mode"])
            res.append({"index": i, "title": c.get("title", f"Clip {i}"),
                        "reason": c.get("reason", ""), "score": c.get("score"),
                        "start": c["start"], "end": c["end"],
                        "file": f"/files/{j['id']}/out/{name}"})
            upd(j, progress=i / len(picks), clips=res)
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
            "groq_key": bool(os.getenv("GROQ_API_KEY")), "ffmpeg": bool(shutil.which("ffmpeg"))}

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
         "duration": 0, "error": None, "clips": []}
    save(j); Q.put(jid)
    return j

@app.post("/api/jobs/{jid}/retry")
def retry(jid: str, options: dict | None = Body(None)):
    j = load(jid)
    if options:
        j["options"] = clean({**j["options"], **options})
    upd(j, status="queued", message="Queued", clips=[], error=None)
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