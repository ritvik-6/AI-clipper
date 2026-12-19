import { useEffect, useState } from "react";
import { useJobs } from "./hooks/useJobs.js";
import { useSettings } from "./hooks/useSettings.js";
import { useUsage } from "./hooks/useUsage.js";
import JobView from "./components/JobView.jsx";
import NewProject from "./components/NewProject.jsx";
import Sidebar from "./components/Sidebar.jsx";
import AnalyticsPage from "./components/AnalyticsPage.jsx";
import StoragePage from "./components/StoragePage.jsx";

function noticesFor(config, provider) {
  if (!config) return [];
  const notes = [];
  if (!config.ffmpeg) notes.push("ffmpeg isn’t on PATH.");
  const selected = provider || "groq";
  if (selected === "groq" && !config.groq_key) {
    notes.push("Add GROQ_API_KEY to your .env and restart the server.");
  }
  return notes;
}

export default function App() {
  if (window.location.pathname.replace(/\/$/, "") === "/analytics") {
    return <AnalyticsPage />;
  }
  if (window.location.pathname.replace(/\/$/, "") === "/storage") {
    return <StoragePage />;
  }
  return <ClipperApp />;
}

function ClipperApp() {
  const { jobs, job, selectedId, setSelectedId, config, refresh, upsert, remove, create, retry } = useJobs();
  const [settings, setSetting] = useSettings();
  const usage = useUsage();
  const [navOpen, setNavOpen] = useState(false);
  const notes = noticesFor(config, settings.provider);

  useEffect(() => {
    if (!navOpen) return undefined;
    const onKey = (event) => { if (event.key === "Escape") setNavOpen(false); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navOpen]);

  useEffect(() => {
    const media = window.matchMedia("(max-width: 760px)");
    const onChange = () => { if (!media.matches) setNavOpen(false); };
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);

  const select = (id) => {
    setSelectedId(id);
    setNavOpen(false);
  };

  return (
    <div className="app">
      <a className="skip" href="#content">Skip to content</a>
      <div className="shell">
      <Sidebar
        jobs={jobs}
        usage={usage}
        selectedId={selectedId}
        open={navOpen}
        onToggle={() => setNavOpen((open) => !open)}
        onClose={() => setNavOpen(false)}
        onSelect={select}
        onNew={() => select(null)}
        onDelete={remove}
      />
      <div className="main-col">
        <header className="topbar">
          <button
            type="button"
            className="menu-btn"
            aria-expanded={navOpen}
            aria-controls="projects"
            onClick={() => setNavOpen((open) => !open)}
          >
            <span className="sr-only">{navOpen ? "Close projects" : "Open projects"}</span>
            <span className="menu-glyph" aria-hidden="true" />
          </button>
          <span className="wordmark">AI Clipper</span>
          <button type="button" className="btn slim" onClick={() => select(null)}>New</button>
        </header>
        {navOpen ? <button type="button" className="scrim" aria-label="Close projects" onClick={() => setNavOpen(false)} /> : null}
        <main id="content">
          {notes.length > 0 ? (
            <div className="notice" role="status">
              {notes.map((note) => <p key={note}>{note}</p>)}
            </div>
          ) : null}
          {job ? (
            <JobView
              key={job.id}
              job={job}
              settings={settings}
              setSetting={setSetting}
              onChange={(next) => {
                if (next?.id) upsert(next);
                refresh();
              }}
              onRetry={retry}
            />
          ) : (
            <NewProject
              s={settings}
              setS={setSetting}
              createJob={create}
              onCreated={(created) => {
                if (created?.id) {
                  upsert(created);
                  setSelectedId(created.id);
                }
                refresh();
              }}
            />
          )}
        </main>
      </div>
      </div>
    </div>
  );
}
