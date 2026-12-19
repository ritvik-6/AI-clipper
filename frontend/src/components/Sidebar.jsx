import { useState } from "react";
import { ago } from "../format.js";
import UsageWidget from "./UsageWidget.jsx";

export default function Sidebar({ jobs, usage, selectedId, onSelect, onDelete, onNew, open, onClose, onToggle }) {
  const [confirmId, setConfirmId] = useState(null);
  const list = Array.isArray(jobs) ? jobs : [];

  return (
      <aside id="projects" className={open ? "sidebar open" : "sidebar"} aria-label="Projects">
        <div className="side-head">
          <span className="wordmark">AI Clipper</span>
          <button type="button" className="primary" onClick={onNew}>New project</button>
        </div>
        <ul className="proj-list">
          {list.map((item) => {
            const name = item?.name || "Untitled";
            const confirming = confirmId === item.id;
            return (
              <li key={item.id} className={(item.id === selectedId ? "on" : "") + (confirming ? " confirming" : "")}>
                {confirming ? (
                  <div className="confirm">
                    <span>Delete this project?</span>
                    <button type="button" className="btn danger" onClick={() => { setConfirmId(null); onDelete(item.id); }}>Delete</button>
                    <button type="button" className="btn" onClick={() => setConfirmId(null)}>Cancel</button>
                  </div>
                ) : (
                  <>
                    <button type="button" className="proj-btn" onClick={() => onSelect(item.id)}>
                      <i className={"status " + (item.status || "")} aria-hidden="true" />
                      <span className="nm">{name}</span>
                      <small>{ago(item.created)}</small>
                      <span className="sr-only">{item.status || "unknown"}</span>
                    </button>
                    <button
                      type="button"
                      className="icon-btn del"
                      aria-label={`Delete ${name}`}
                      onClick={() => setConfirmId(item.id)}
                    >
                      ×
                    </button>
                  </>
                )}
              </li>
            );
          })}
        </ul>
        {list.length === 0 ? <p className="side-empty">No projects yet</p> : null}
        <nav className="side-tools" aria-label="Tools">
          <a className="side-tool-link" href="/analytics">
            <span className="side-tool-icon" aria-hidden="true">↗</span>
            <span>Token analytics</span>
          </a>
          <a className="side-tool-link" href="/storage">
            <span className="side-tool-icon" aria-hidden="true">▤</span>
            <span>Storage cleanup</span>
          </a>
        </nav>
        <div id="usage-slot">
          <UsageWidget usage={usage} />
        </div>
    </aside>
  );
}
