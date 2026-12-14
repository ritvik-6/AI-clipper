import { useEffect, useRef, useState } from "react";
import { tc } from "../format.js";
import { usePrefersReducedMotion } from "../hooks/usePrefersReducedMotion.js";

export function CopyButton({ text, label, copiedLabel = "Copied" }) {
  const [copied, setCopied] = useState(false);
  const timer = useRef(0);

  useEffect(() => () => window.clearTimeout(timer.current), []);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text || "");
      setCopied(true);
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1400);
    } catch {
      setCopied(false);
    }
  };

  return (
    <button type="button" className={"btn" + (copied ? " copied" : "")} onClick={copy}>
      {copied ? (
        <>
          <svg className="mini-check" viewBox="0 0 16 16" aria-hidden="true">
            <path d="M3.5 8.2l3 3L12.5 5" pathLength="1" />
          </svg>
          {copiedLabel}
        </>
      ) : label}
    </button>
  );
}

function Score({ value }) {
  const n = Math.max(0, Math.min(100, Number(value) || 0));
  const circ = 2 * Math.PI * 8;
  return (
    <span className="score" title={`Score ${Math.round(n)}`}>
      <svg viewBox="0 0 20 20" aria-hidden="true">
        <circle className="score-track" cx="10" cy="10" r="8" />
        <circle
          className="score-value"
          cx="10"
          cy="10"
          r="8"
          strokeDasharray={circ}
          strokeDashoffset={circ * (1 - n / 100)}
        />
      </svg>
      <span className="nums">{Math.round(n)}</span>
    </span>
  );
}

export default function ClipCard({ job, c, active, pulse, enter }) {
  const ref = useRef(null);
  const reduced = usePrefersReducedMotion();
  const [open, setOpen] = useState(false);
  const reason = c?.reason || "";
  const long = reason.length > 140;
  const start = Number(c?.start) || 0;
  const end = Number(c?.end) || start;
  const length = Math.max(0, Math.round(end - start));

  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    if (!active) {
      el.classList.remove("pulse");
      return undefined;
    }
    el.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "center" });
    if (reduced) return undefined;
    el.classList.remove("pulse");
    void el.offsetWidth;
    el.classList.add("pulse");
    return undefined;
  }, [active, pulse, reduced]);

  return (
    <article
      ref={ref}
      id={c?.index != null ? `clip-${c.index}` : undefined}
      className={"clip" + (active ? " active" : "") + (enter ? " enter" : "")}
      style={enter ? { "--i": c?.index || 1 } : undefined}
    >
      <video src={c?.file || undefined} controls preload="metadata" playsInline />
      <div className="clip-title">
        <h3>{c?.index != null ? `${c.index}. ` : ""}{c?.title || "Untitled clip"}</h3>
        {c?.score != null ? <Score value={c.score} /> : null}
      </div>
      <p className="meta nums">{tc(start)}–{tc(end)} · {length}s</p>
      {reason ? <p className={open || !long ? "reason" : "reason clamp"}>{reason}</p> : null}
      {long ? (
        <button type="button" className="text-btn" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? "Less" : "More"}
        </button>
      ) : null}
      <div className="row clip-actions">
        {job?.id != null && c?.index != null ? (
          <a className="btn" href={`/api/jobs/${job.id}/clips/${c.index}/download`}>Download</a>
        ) : null}
        <CopyButton text={c?.title || ""} label="Copy title" />
      </div>
    </article>
  );
}
