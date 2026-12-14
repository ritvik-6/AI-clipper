import { useEffect, useRef, useState } from "react";
import { makeStory } from "../api.js";
import { num, splitError } from "../format.js";
import { usePrefersReducedMotion } from "../hooks/usePrefersReducedMotion.js";
import ClipCard, { CopyButton } from "./ClipCard.jsx";
import ErrorBox from "./ErrorBox.jsx";
import ProgressPanel from "./ProgressPanel.jsx";
import Settings from "./Settings.jsx";
import Timeline from "./Timeline.jsx";

function Skeleton({ index }) {
  return (
    <div className="clip skeleton" aria-hidden="true" style={{ "--i": index }}>
      <div className="sk-video" />
      <div className="sk-line" />
      <div className="sk-line short" />
    </div>
  );
}

export default function JobView({ job, settings, setSetting, onChange, onRetry }) {
  const reduced = usePrefersReducedMotion();
  const [active, setActive] = useState(null);
  const [pulse, setPulse] = useState(0);
  const [regen, setRegen] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [storyBusy, setStoryBusy] = useState(false);
  const [storyError, setStoryError] = useState("");
  const [actionError, setActionError] = useState("");
  const prevStatus = useRef(job?.status);
  const [phase, setPhase] = useState(job?.status === "done" ? "settled" : "live");

  useEffect(() => {
    const previous = prevStatus.current;
    prevStatus.current = job?.status;
    if (job?.status === "done" && previous !== "done") {
      setPhase("celebrate");
      const timer = window.setTimeout(() => setPhase("settled"), reduced ? 0 : 700);
      return () => window.clearTimeout(timer);
    }
    if (job?.status !== "done") setPhase("live");
    return undefined;
  }, [job?.status, reduced]);

  const clips = Array.isArray(job?.clips) ? job.clips : [];
  const settled = phase === "settled" && job?.status === "done";
  const headline = job?.status === "error" ? splitError(actionError || job?.error).headline : "";
  const statusLine = job?.status === "queued"
    ? "You’re in the queue."
    : job?.status === "running"
      ? (job.message || "Working.")
      : job?.status === "error"
        ? headline
        : job?.status === "done"
          ? "Done."
          : "";

  const retry = async (opts) => {
    setRegen(false);
    setRetrying(true);
    setActionError("");
    try {
      const updated = await onRetry(job.id, opts);
      onChange(updated);
    } catch (error) {
      setActionError(error.message || "Retry failed.");
    } finally {
      setRetrying(false);
    }
  };

  const buildStory = async () => {
    setStoryError("");
    setStoryBusy(true);
    try {
      const updated = await makeStory(job.id);
      onChange(updated);
    } catch (error) {
      setStoryError(error.message || "Storyline failed.");
    } finally {
      setStoryBusy(false);
    }
  };

  const pick = (index) => {
    setActive(index);
    setPulse((n) => n + 1);
  };

  const expected = Math.max(Number(job?.options?.clips) || 5, clips.length, 1);
  const byIndex = new Map(clips.filter((clip) => clip && clip.index != null).map((clip) => [clip.index, clip]));
  const gridItems = job?.status === "running"
    ? Array.from({ length: expected }, (_, n) => {
      const index = n + 1;
      const clip = byIndex.get(index);
      return clip ? { kind: "clip", key: index, clip } : { kind: "sk", key: `sk-${index}`, index };
    })
    : clips.map((clip, n) => ({ kind: "clip", key: clip?.index ?? `c-${n}`, clip }));
  const showGrid = job?.status === "running" || job?.status === "done" || (job?.status === "error" && clips.length > 0);

  return (
    <div className="job">
      <header className="job-head">
        <h2>{job?.name || "Untitled project"}</h2>
      </header>
      <p className="sr-only" aria-live="polite">{statusLine}</p>

      <ProgressPanel
        job={job}
        compact={settled}
        forceComplete={job?.status === "done" && phase !== "live"}
      />

      {job?.status === "error" ? (
        <ErrorBox error={actionError || job?.error} onRetry={() => retry()} busy={retrying} />
      ) : null}

      {settled ? (
        <div className="reveal">
          <Timeline job={job} active={active} onPick={pick} />
          {Number(job?.tokens) > 0 ? <p className="meta">Tokens used for this project: {num(job.tokens)}</p> : null}
          <div className="row">
            <button type="button" className="btn" onClick={() => setRegen((v) => !v)} aria-expanded={regen}>
              Regenerate with new settings
            </button>
            {clips.length > 1 ? (
              <button type="button" className="btn" disabled={storyBusy} onClick={buildStory}>
                {storyBusy ? "Building storyline…" : job?.story ? "Rebuild storyline video" : "Make storyline video"}
              </button>
            ) : null}
          </div>
          {storyError ? <p className="field-error" role="alert">{storyError}</p> : null}
          {regen ? (
            <div className="regen">
              <Settings s={settings} setS={setSetting} />
              <button type="button" className="primary" onClick={() => retry(settings)} disabled={retrying}>
                {retrying ? "Starting…" : "Make clips again"}
              </button>
            </div>
          ) : null}
          {job?.story ? (
            <article className="story">
              <video src={`${job.story.file || ""}?t=${Math.floor(job.updated || 0)}`} controls preload="metadata" playsInline />
              <div>
                <h3>{job.story.title || "Storyline"}</h3>
                {job.story.description ? <p className="reason">{job.story.description}</p> : null}
                {Array.isArray(job.story.order) && job.story.order.length ? (
                  <p className="meta nums">Clip order: {job.story.order.join(" → ")}</p>
                ) : null}
                <div className="row">
                  <a className="btn" href={`/api/jobs/${job.id}/story/download`}>Download</a>
                  <CopyButton
                    text={`${job.story.title || ""}\n\n${job.story.description || ""}`.trim()}
                    label="Copy title + description"
                  />
                </div>
              </div>
            </article>
          ) : null}
        </div>
      ) : null}

      {showGrid ? (
        <div className="grid">
          {gridItems.map((item, i) => (
            item.kind === "sk"
              ? <Skeleton key={item.key} index={item.index} />
              : (
                <ClipCard
                  key={item.key}
                  job={job}
                  c={item.clip}
                  active={active === item.clip?.index}
                  pulse={pulse}
                  enter
                />
              )
          ))}
        </div>
      ) : null}
    </div>
  );
}
