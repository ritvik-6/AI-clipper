import { useEffect, useRef, useState } from "react";
import { getStorage, saveStorage } from "../api.js";
import { formatBytes } from "../format.js";

export default function StoragePage() {
  const [days, setDays] = useState(30);
  const [enabled, setEnabled] = useState(false);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const initialized = useRef(false);

  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    getStorage(days).then((result) => {
      if (!active) return;
      if (!initialized.current) {
        initialized.current = true;
        setEnabled(result.retention_days != null);
        if (result.retention_days && result.retention_days !== days) setDays(result.retention_days);
      }
      setData(result);
    }).catch((err) => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [days, refresh]);

  const save = async () => {
    if (enabled && !window.confirm(`Enable automatic deletion of completed projects older than ${days} days? Their files will be permanently removed, including any eligible projects now.`)) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await saveStorage(enabled ? days : null);
      setNotice(enabled ? "Automatic cleanup saved. Eligible projects will be removed shortly." : "Automatic cleanup disabled.");
      setRefresh((n) => n + 1);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="analytics-page">
      <header className="analytics-topbar">
        <a className="analytics-brand" href="/">AI Clipper</a>
        <a className="analytics-back" href="/">← Back to projects</a>
      </header>
      <main className="analytics-main">
        <div className="analytics-heading-row">
          <div>
            <p className="analytics-eyebrow">LOCAL SETTINGS</p>
            <h1>Storage cleanup</h1>
            <p className="analytics-lede">Manage how long completed projects and their files stay on disk.</p>
          </div>
        </div>
        {error ? <div className="analytics-error" role="alert">{error}</div> : null}
        {notice ? <p role="status">{notice}</p> : null}
        <section className="analytics-panel storage-settings">
          <h2>Automatic cleanup</h2>
          <label className="check"><input type="checkbox" checked={enabled} onChange={(e) => { setEnabled(e.target.checked); setNotice(""); }} /> Enable automatic cleanup</label>
          <label>Keep completed projects for
            <select value={days} onChange={(e) => { setDays(Number(e.target.value)); setNotice(""); }}>
              <option value={7}>7 days</option><option value={30}>30 days</option><option value={90}>90 days</option>
            </select>
          </label>
          <p>Cleanup runs on startup and about once an hour when enabled. It permanently deletes eligible project records and files. Queued, running, and failed projects are kept.</p>
          <div className="storage-actions">
            <button className="primary" type="button" disabled={busy || !data} onClick={save}>{busy ? "Saving…" : "Save setting"}</button>
            <button className="btn" type="button" onClick={() => setRefresh((n) => n + 1)}>Refresh usage</button>
          </div>
        </section>
        <section className="analytics-panel storage-settings">
          <h2>Disk usage</h2>
          {data ? <>
            <p>Project files use <strong>{formatBytes(data.total_bytes)}</strong>.</p>
            <p>At {days} days, <strong>{data.eligible_jobs} completed projects</strong> ({formatBytes(data.eligible_bytes)}) are eligible for cleanup.</p>
            <p>{data.last_cleanup ? `Last cleanup ${new Date(data.last_cleanup.at * 1000).toLocaleString()} · ${data.last_cleanup.removed} removed · ${formatBytes(data.last_cleanup.bytes)} freed${data.last_cleanup.failed ? ` · ${data.last_cleanup.failed} could not be removed` : ""}` : "No cleanup has run yet."}</p>
          </> : <p>Loading disk usage…</p>}
        </section>
      </main>
    </div>
  );
}
