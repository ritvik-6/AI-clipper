import { useEffect, useRef, useState } from "react";

const STAGES = [
  ["download", "Fetch video"],
  ["transcribe", "Transcribe speech"],
  ["analyze", "Find the best moments"],
  ["render", "Cut and caption clips"],
];
const SWATCHES = ["#FFD60A", "#3446FF", "#FF5C8A", "#2ED573", "#FFFFFF"];
const DEFAULTS = { clips: 5, min_len: 25, max_len: 60, whisper: "small", mode: "blur",
  provider: "groq", llm: "", upper: true, highlight: "#FFD60A", font_size: 80 };

const api = async (url, opts) => {
  const r = await fetch(url, opts);
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
};
const ago = (t) => {
  const s = Math.max(0, Date.now() / 1000 - t);
  return s < 60 ? "just now" : s < 3600 ? `${Math.floor(s / 60)}m ago` : s < 86400 ? `${Math.floor(s / 3600)}h ago` : `${Math.floor(s / 86400)}d ago`;
};
const tc = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const num = (x) => Number(x || 0).toLocaleString();

function useSettings() {
  const [s, set] = useState(() => {
    try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem("settings")) }; } catch { return DEFAULTS; }
  });
  useEffect(() => localStorage.setItem("settings", JSON.stringify(s)), [s]);
  return [s, (k, v) => set((p) => ({ ...p, [k]: v }))];
}

function Usage({ u }) {
  if (!u) return null;
  const pct = u.daily_limit ? Math.min(100, (u.today / u.daily_limit) * 100) : 0;
  return (
    <div style={{ marginTop: 16, fontSize: 13, lineHeight: 1.5 }}>
      <b>Tokens today:</b> {num(u.today)}{u.daily_limit ? ` / ${num(u.daily_limit)}` : ""}
      {u.daily_limit > 0 && (
        <div style={{ height: 6, borderRadius: 3, background: "rgba(128,128,128,.3)", margin: "4px 0" }}>
          <i style={{ display: "block", height: "100%", borderRadius: 3, width: `${pct}%`, background: pct > 85 ? "#C62F3E" : "#3446FF" }} />
        </div>
      )}
      {u.remaining != null && <div>Left today: {num(u.remaining)}</div>}
      <div style={{ opacity: 0.7 }}>All time: {num(u.total)} ({u.calls} calls)</div>
    </div>
  );
}

function Settings({ s, setS }) {
  return (
    <div className="settings">
      <label>Clips: <b>{s.clips}</b>
        <input type="range" min="1" max="15" value={s.clips} onChange={(e) => setS("clips", +e.target.value)} />
      </label>
      <div className="row">
        <label>Min length (s, soft)
          <input type="number" value={s.min_len} onChange={(e) => setS("min_len", +e.target.value)} />
        </label>
        <label>Max length (s, soft)
          <input type="number" value={s.max_len} onChange={(e) => setS("max_len", +e.target.value)} />
        </label>
      </div>
      <fieldset>
        <legend>Framing</legend>
        <div className="seg">
          {[["blur", "Blurred background"], ["crop", "Center crop"]].map(([v, l]) => (
            <button key={v} type="button" className={s.mode === v ? "on" : ""} onClick={() => setS("mode", v)}>{l}</button>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend>Subtitles</legend>
        <label className="check"><input type="checkbox" checked={s.upper} onChange={(e) => setS("upper", e.target.checked)} /> Uppercase</label>
        <div className="swatches" role="radiogroup" aria-label="Highlight color">
          {SWATCHES.map((c) => (
            <button key={c} type="button" role="radio" aria-checked={s.highlight === c} aria-label={c}
              className={s.highlight === c ? "sw on" : "sw"} style={{ background: c }} onClick={() => setS("highlight", c)} />
          ))}
        </div>
        <label>Size: <b>{s.font_size}</b>
          <input type="range" min="40" max="140" value={s.font_size} onChange={(e) => setS("font_size", +e.target.value)} />
        </label>
      </fieldset>
      <details>
        <summary>Advanced</summary>
        <label>Whisper model
          <select value={s.whisper} onChange={(e) => setS("whisper", e.target.value)}>
            {["tiny", "base", "small", "medium", "large-v3"].map((m) => <option key={m}>{m}</option>)}
          </select>
        </label>
        <label>Provider
          <select value={s.provider} onChange={(e) => setS("provider", e.target.value)}>
            {["groq", "ollama", "anthropic"].map((m) => <option key={m}>{m}</option>)}
          </select>
        </label>
        <label>LLM model (blank = .env default)
          <input value={s.llm} placeholder="openai/gpt-oss-120b" onChange={(e) => setS("llm", e.target.value)} />
        </label>
      </details>
    </div>
  );
}

function NewProject({ s, setS, onCreated }) {
  const [tab, setTab] = useState("file");
  const [file, setFile] = useState(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [drag, setDrag] = useState(false);

  const go = async () => {
    setErr(""); setBusy(true);
    const fd = new FormData();
    if (tab === "file" && file) fd.append("file", file);
    else fd.append("url", url);
    fd.append("options", JSON.stringify(s));
    try { onCreated(await api("/api/jobs", { method: "POST", body: fd })); }
    catch (e) { setErr(e.message); }
    setBusy(false);
  };

  return (
    <div className="new">
      <h1>Drop a long video.<br />Get clips that are ready to post.</h1>
      <div className="tabs">
        <button className={tab === "file" ? "on" : ""} onClick={() => setTab("file")}>Upload file</button>
        <button className={tab === "url" ? "on" : ""} onClick={() => setTab("url")}>Paste link</button>
      </div>
      {tab === "file" ? (
        <label className={"drop" + (drag ? " drag" : "")}
          onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
          onDrop={(e) => { e.preventDefault(); setDrag(false); setFile(e.dataTransfer.files[0]); }}>
          <input type="file" accept="video/*,audio/*" hidden onChange={(e) => setFile(e.target.files[0])} />
          {file ? <b>{file.name}</b> : <span>Drop a video here, or <u>browse</u></span>}
        </label>
      ) : (
        <input className="url" placeholder="https://youtube.com/watch?v=…" value={url} onChange={(e) => setUrl(e.target.value)} />
      )}
      <Settings s={s} setS={setS} />
      {err && <p className="err">{err}</p>}
      <button className="primary" disabled={busy || (tab === "file" ? !file : !url.trim())} onClick={go}>
        {busy ? "Uploading…" : "Make clips"}
      </button>
    </div>
  );
}

function Timeline({ job, active, onPick }) {
  const [tip, setTip] = useState(null);
  const total = job.duration || Math.max(...job.clips.map((c) => c.end), 1);
  return (
    <div className="timeline" aria-label="Clip positions in the source video">
      {job.clips.map((c) => (
        <button key={c.index} className={active === c.index ? "seg-bar on" : "seg-bar"}
          style={{ left: `${(c.start / total) * 100}%`, width: `${Math.max(((c.end - c.start) / total) * 100, 0.8)}%` }}
          onMouseEnter={() => setTip(c)} onMouseLeave={() => setTip(null)} onClick={() => onPick(c.index)}
          aria-label={c.title} />
      ))}
      <div className="tip">{tip ? `${tip.title} · ${tc(tip.start)}–${tc(tip.end)}` : `Source: ${tc(total)}`}</div>
    </div>
  );
}

function ClipCard({ job, c, active }) {
  const ref = useRef();
  useEffect(() => { if (active) ref.current?.scrollIntoView({ behavior: "smooth", block: "center" }); }, [active]);
  return (
    <div ref={ref} className={"clip" + (active ? " active" : "")}>
      <video src={c.file} controls preload="metadata" />
      <h3>{c.index}. {c.title}</h3>
      <p className="meta">{c.score != null && <>Score {c.score} · </>}{tc(c.start)}–{tc(c.end)} · {Math.round(c.end - c.start)}s</p>
      <p className="reason">{c.reason}</p>
      <div className="row">
        <a className="btn" href={`/api/jobs/${job.id}/clips/${c.index}/download`}>Download</a>
        <button className="btn" onClick={() => navigator.clipboard.writeText(c.title)}>Copy title</button>
      </div>
    </div>
  );
}

function JobView({ job, s, setS, onChange }) {
  const [active, setActive] = useState(null);
  const [regen, setRegen] = useState(false);
  const [sbusy, setSbusy] = useState(false);
  const [serr, setSerr] = useState("");
  const idx = STAGES.findIndex(([k]) => k === job.stage);
  const retry = async (opts) => { setRegen(false); await api(`/api/jobs/${job.id}/retry`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(opts || null) }); onChange(); };
  const makeStory = async () => {
    setSerr(""); setSbusy(true);
    try { await api(`/api/jobs/${job.id}/story`, { method: "POST" }); onChange(); }
    catch (e) { setSerr(e.message); }
    setSbusy(false);
  };
  return (
    <div className="job">
      <h2>{job.name}</h2>
      {job.status !== "done" && (
        <ol className="stages">
          {STAGES.map(([k, l], i) => {
            if (k === "download" && job.source_type === "file") return null;
            const st = job.status === "error" && i === idx ? "fail" : i < idx ? "ok" : i === idx && job.status !== "queued" ? "run" : "";
            return (
              <li key={k} className={st}>
                <span>{l}</span>
                {st === "run" && <div className="bar"><i style={{ width: `${(job.progress || 0) * 100}%` }} /></div>}
              </li>
            );
          })}
        </ol>
      )}
      {job.status === "error" && (
        <div className="errbox"><p>{job.error}</p><button className="primary" onClick={() => retry()}>Retry</button></div>
      )}
      {job.status === "done" && (
        <>
          <Timeline job={job} active={active} onPick={setActive} />
          {job.tokens > 0 && <p className="meta">Tokens used for this job: {num(job.tokens)}</p>}
          <div className="row">
            <button className="btn" onClick={() => setRegen(!regen)}>Regenerate with new settings</button>
            {job.clips.length > 1 && (
              <button className="btn" disabled={sbusy} onClick={makeStory}>
                {sbusy ? "Building storyline…" : job.story ? "Rebuild storyline video" : "Make storyline video"}
              </button>
            )}
          </div>
          {serr && <p className="err">{serr}</p>}
          {regen && (<><Settings s={s} setS={setS} /><button className="primary" onClick={() => retry(s)}>Make clips again</button></>)}
          {job.story && (
            <div className="clip" style={{ maxWidth: 360, margin: "16px 0" }}>
              <video src={`${job.story.file}?t=${Math.floor(job.updated || 0)}`} controls preload="metadata" />
              <h3>{job.story.title}</h3>
              <p className="reason">{job.story.description}</p>
              <p className="meta">Clip order: {job.story.order.join(" → ")}</p>
              <div className="row">
                <a className="btn" href={`/api/jobs/${job.id}/story/download`}>Download</a>
                <button className="btn" onClick={() => navigator.clipboard.writeText(`${job.story.title}\n\n${job.story.description}`)}>Copy title + description</button>
              </div>
            </div>
          )}
          <div className="grid">{job.clips.map((c) => <ClipCard key={c.index} job={job} c={c} active={active === c.index} />)}</div>
        </>
      )}
    </div>
  );
}

export default function App() {
  const [jobs, setJobs] = useState([]);
  const [sel, setSel] = useState(null);
  const [cfg, setCfg] = useState(null);
  const [usage, setUsage] = useState(null);
  const [s, setS] = useSettings();
  const refresh = () => {
    api("/api/jobs").then(setJobs).catch(() => {});
    api("/api/usage").then(setUsage).catch(() => {});
  };
  useEffect(() => { refresh(); api("/api/config").then(setCfg).catch(() => {}); const t = setInterval(refresh, 1500); return () => clearInterval(t); }, []);
  const job = jobs.find((j) => j.id === sel);
  const del = async (id) => { await api(`/api/jobs/${id}`, { method: "DELETE" }); if (sel === id) setSel(null); refresh(); };

  return (
    <div className="app">
      <aside>
        <button className="primary" onClick={() => setSel(null)}>New project</button>
        <ul>
          {jobs.map((j) => (
            <li key={j.id} className={j.id === sel ? "on" : ""}>
              <button onClick={() => setSel(j.id)}>
                <i className={"dot " + j.status} />
                <span className="nm">{j.name}</span>
                <small>{ago(j.created)}</small>
              </button>
              <button className="x" aria-label="Delete project" onClick={() => del(j.id)}>×</button>
            </li>
          ))}
        </ul>
        <Usage u={usage} />
      </aside>
      <main>
        {cfg && (!cfg.ffmpeg || !cfg.groq_key) && (
          <p className="errbox">
            {!cfg.ffmpeg && "ffmpeg isn't on PATH. "}{!cfg.groq_key && "Add GROQ_API_KEY to your .env and restart the server."}
          </p>
        )}
        {job ? <JobView job={job} s={s} setS={setS} onChange={refresh} />
              : <NewProject s={s} setS={setS} onCreated={(j) => { setSel(j.id); refresh(); }} />}
      </main>
    </div>
  );
}