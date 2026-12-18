import { useEffect, useState } from "react";
import { useGlide } from "../hooks/useGlide.js";
import { usePrefersReducedMotion } from "../hooks/usePrefersReducedMotion.js";
import { STAGES, overallTarget, stageStatus, stageTarget, visibleStages } from "../progress.js";

const RADIUS = 54;
const CIRC = 2 * Math.PI * RADIUS;

function useFlavor(stageId, active, reduced) {
  const lines = STAGES.find((stage) => stage.id === stageId)?.lines || [];
  const [index, setIndex] = useState(0);
  const [visible, setVisible] = useState(true);

  useEffect(() => {
    setIndex(0);
    setVisible(true);
  }, [stageId]);

  useEffect(() => {
    if (!active || lines.length < 2) return undefined;
    let fade = 0;
    const timer = setInterval(() => {
      if (reduced) {
        setIndex((n) => (n + 1) % lines.length);
        return;
      }
      setVisible(false);
      fade = window.setTimeout(() => {
        setIndex((n) => (n + 1) % lines.length);
        setVisible(true);
      }, 180);
    }, 3000);
    return () => {
      clearInterval(timer);
      clearTimeout(fade);
    };
  }, [active, stageId, reduced, lines.length]);

  return { text: lines[index] || "", visible };
}

function Mark({ kind }) {
  if (kind !== "done" && kind !== "fail") return null;
  const d = kind === "done" ? "M6 12.5l4 4L18 8" : "M8 8l8 8M16 8l-8 8";
  return (
    <svg className="mark" viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} pathLength="1" />
    </svg>
  );
}

export default function ProgressPanel({ job, compact, forceComplete }) {
  const reduced = usePrefersReducedMotion();
  const target = forceComplete ? 1 : overallTarget(job);
  const shown = useGlide(target, job?.id || "none", reduced);
  const stageShown = useGlide(forceComplete ? 1 : stageTarget(job), `${job?.id || "none"}:${job?.stage || ""}`, reduced);
  const stages = visibleStages(job?.source_type);
  const activeMeta = STAGES.find((stage) => stage.id === job?.stage);
  const flavor = useFlavor(job?.stage, job?.status === "running", reduced);
  const pct = Math.round((Number.isFinite(shown) ? shown : 0) * 100);
  const known = job?.progress_known ?? !!activeMeta?.known;
  const message = job?.message || activeMeta?.label || "Working";

  useEffect(() => {
    if (job?.status === "running") document.title = `${pct}% · AI Clipper`;
    else document.title = "AI Clipper";
  }, [pct, job?.status]);

  useEffect(() => () => { document.title = "AI Clipper"; }, []);

  if (!job) return null;

  if (job.status === "queued" && !compact) {
    return (
      <section className="progress-panel is-queued" aria-label="Progress">
        <div className="ambient" aria-hidden="true" />
        <div className="queue">
          <span className="queue-orb" aria-hidden="true" />
          <div>
            <h3>You’re in the queue</h3>
            <p>{job.message || "We’ll start as soon as the previous project finishes."}</p>
          </div>
        </div>
      </section>
    );
  }

  const clipCount = Array.isArray(job.clips) ? job.clips.length : 0;

  return (
    <section className={"progress-panel" + (compact ? " is-compact" : "")} aria-label="Progress">
      <div className="ambient" aria-hidden="true" />
      <div className="fold fold-full">
        <div className="fold-inner">
          <div className="progress-layout">
            <div
              className={"ring" + (job.status === "error" ? " is-error" : "")}
              role="progressbar"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={pct}
              aria-label="Overall progress"
            >
              <svg viewBox="0 0 128 128">
                <circle className="ring-track" cx="64" cy="64" r={RADIUS} />
                <circle
                  className="ring-value"
                  cx="64"
                  cy="64"
                  r={RADIUS}
                  strokeDasharray={CIRC}
                  strokeDashoffset={CIRC * (1 - (Number.isFinite(shown) ? shown : 0))}
                />
              </svg>
              <span className="ring-label nums">{pct}%</span>
            </div>

            <div className="stepper">
              <div className="stepper-line" aria-hidden="true">
                <div className="stepper-line-fill" style={{ transform: `scaleY(${Number.isFinite(shown) ? shown : 0})` }} />
              </div>
              <ol className="steps">
                {stages.map((stage) => {
                  const state = stageStatus(job, stage.id);
                  const isActive = state === "active";
                  return (
                    <li key={stage.id} className={"step " + state} aria-current={isActive ? "step" : undefined}>
                      <span className="step-dot">
                        <Mark kind={state === "done" ? "done" : state === "fail" ? "fail" : ""} />
                      </span>
                      <div className="step-body">
                        <span className="step-label">{stage.label}</span>
                        <div className={"step-extra" + (isActive ? " open" : "")}>
                          <div>
                            <p className="step-msg">{message}</p>
                            {flavor.text ? (
                              <p className={"step-flavor" + (flavor.visible ? " show" : "")}>{flavor.text}</p>
                            ) : null}
                            {known ? (
                              <div
                                className="meter"
                                role="progressbar"
                                aria-valuemin={0}
                                aria-valuemax={100}
                                aria-valuenow={Math.round(stageShown * 100)}
                                aria-label={`${stage.label} progress`}
                              >
                                <i style={{ transform: `scaleX(${stageShown})` }} />
                              </div>
                            ) : (
                              <div className="meter indeterminate" role="progressbar" aria-label={`${stage.label} in progress`}>
                                <i />
                              </div>
                            )}
                          </div>
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ol>
            </div>
          </div>
        </div>
      </div>

      <div className="fold fold-compact">
        <div className="fold-inner">
          <div className="done-row">
            <span className="done-check" aria-hidden="true">
              <svg className="mark" viewBox="0 0 24 24">
                <path d="M6 12.5l4 4L18 8" pathLength="1" />
              </svg>
            </span>
            <div>
              <strong>Done</strong>
              <span className="meta">{clipCount} {clipCount === 1 ? "clip" : "clips"}</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
