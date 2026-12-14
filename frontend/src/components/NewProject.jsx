import { useState } from "react";
import { formatBytes, validateUrl } from "../format.js";
import { useGlide } from "../hooks/useGlide.js";
import { usePrefersReducedMotion } from "../hooks/usePrefersReducedMotion.js";
import Settings from "./Settings.jsx";

function isProbablyMedia(file) {
  if (!file) return false;
  if (!file.type) return true;
  return file.type.startsWith("video/") || file.type.startsWith("audio/");
}

export default function NewProject({ s, setS, onCreated, createJob }) {
  const reduced = usePrefersReducedMotion();
  const [tab, setTab] = useState("file");
  const [file, setFile] = useState(null);
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [drag, setDrag] = useState(false);
  const [upload, setUpload] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const shown = useGlide(busy ? upload : 0, attempt, reduced);
  const urlError = validateUrl(url);
  const pct = Math.round(shown * 100);

  const chooseFile = (next) => {
    if (!next) return;
    if (!isProbablyMedia(next)) {
      setFile(null);
      setErr("Choose a video or audio file.");
      return;
    }
    setErr("");
    setFile(next);
  };

  const go = async () => {
    if (tab === "url" && (urlError || !url.trim())) return;
    setErr("");
    setBusy(true);
    setUpload(0);
    setAttempt((n) => n + 1);
    const body = new FormData();
    if (tab === "file" && file) body.append("file", file);
    else body.append("url", url.trim());
    body.append("options", JSON.stringify(s));
    try {
      const job = await createJob(body, (fraction) => setUpload(fraction));
      setUpload(1);
      onCreated(job);
    } catch (error) {
      setErr(error.message || "Upload failed.");
      setBusy(false);
    }
  };

  const onTabKey = (event) => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    setTab((current) => (current === "file" ? "url" : "file"));
  };

  const canSubmit = !busy && (tab === "file" ? !!file : !!url.trim() && !urlError);

  return (
    <div className="new">
      <h1>Drop a long video.<br />Get clips that are ready to post.</h1>
      <p className="lede">We transcribe the whole thing, keep the moments worth posting, and render vertical clips with highlighted captions.</p>

      <div className="tabs" role="tablist" aria-label="Source" onKeyDown={onTabKey}>
        <span className={"tab-indicator" + (tab === "url" ? " right" : "")} aria-hidden="true" />
        <button type="button" role="tab" id="tab-file" aria-selected={tab === "file"} aria-controls="panel-file" tabIndex={tab === "file" ? 0 : -1} onClick={() => setTab("file")}>Upload file</button>
        <button type="button" role="tab" id="tab-url" aria-selected={tab === "url"} aria-controls="panel-url" tabIndex={tab === "url" ? 0 : -1} onClick={() => setTab("url")}>Paste link</button>
      </div>

      {tab === "file" ? (
        <label
          id="panel-file"
          role="tabpanel"
          aria-labelledby="tab-file"
          className={"drop" + (drag ? " drag" : "") + (busy ? " busy" : "")}
          onDragOver={(e) => { e.preventDefault(); if (!busy) setDrag(true); }}
          onDragLeave={() => setDrag(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            if (!busy) chooseFile(e.dataTransfer.files?.[0]);
          }}
        >
          <input
            className="sr-only"
            type="file"
            accept="video/*,audio/*"
            disabled={busy}
            onChange={(e) => chooseFile(e.target.files?.[0])}
          />
          {file ? (
            <span className="drop-file">
              <strong>{file.name}</strong>
              <small className="nums">{formatBytes(file.size)}</small>
            </span>
          ) : (
            <span className="drop-hint">Drop a video here, or <u>browse</u></span>
          )}
          {busy ? (
            <span className="upload-block">
              <span className="meter" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct} aria-label="Upload progress">
                <i style={{ transform: `scaleX(${shown})` }} />
              </span>
              <small className="nums">{pct}% · {file ? `${file.name} · ${formatBytes(file.size)}` : "Sending link"}</small>
            </span>
          ) : null}
        </label>
      ) : (
        <div id="panel-url" role="tabpanel" aria-labelledby="tab-url" className="url-field">
          <input
            className={urlError ? "url invalid" : "url"}
            placeholder="https://youtube.com/watch?v=…"
            value={url}
            inputMode="url"
            autoComplete="off"
            aria-invalid={urlError ? "true" : "false"}
            aria-describedby={urlError ? "url-error" : undefined}
            onChange={(e) => setUrl(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && canSubmit) go(); }}
          />
          {urlError ? <p id="url-error" className="field-error">{urlError}</p> : null}
          {busy ? (
            <span className="upload-block">
              <span className={"meter" + (shown > 0 ? "" : " indeterminate")} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={shown > 0 ? pct : undefined} aria-label="Upload progress">
                <i style={shown > 0 ? { transform: `scaleX(${shown})` } : undefined} />
              </span>
              <small>Sending the link…</small>
            </span>
          ) : null}
        </div>
      )}

      <Settings s={s} setS={setS} />
      {err ? <p className="field-error" role="alert">{err}</p> : null}
      <button type="button" className="primary make" onClick={go} disabled={!canSubmit} aria-busy={busy}>
        {busy ? "Uploading…" : "Make clips"}
      </button>
    </div>
  );
}
