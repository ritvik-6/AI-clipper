import { useState } from "react";
import { tc } from "../format.js";

export default function Timeline({ job, active, onPick }) {
  const clips = Array.isArray(job?.clips) ? job.clips : [];
  const [tip, setTip] = useState(null);
  if (!clips.length) return null;

  const ends = clips.map((clip) => Number(clip?.end) || 0);
  const duration = Number(job?.duration);
  const total = duration > 0 ? duration : Math.max(1, ...ends);

  return (
    <div className="timeline-wrap">
      <div className="timeline" role="group" aria-label="Clip positions in the source video">
        {clips.map((clip, index) => {
          const start = Number(clip?.start) || 0;
          const end = Math.max(start, Number(clip?.end) || start);
          const left = (start / total) * 100;
          const width = Math.max(((end - start) / total) * 100, 0.8);
          const mid = ((start + end) / 2 / total) * 100;
          const align = mid < 14 ? "start" : mid > 86 ? "end" : "center";
          const shown = tip && tip.index === clip.index;
          return (
            <button
              key={clip.index ?? index}
              type="button"
              className={active === clip.index ? "seg-bar on" : "seg-bar"}
              style={{ left: `${left}%`, width: `${width}%`, "--d": `${index * 40}ms` }}
              onMouseEnter={() => setTip(clip)}
              onMouseLeave={() => setTip((current) => (current?.index === clip.index ? null : current))}
              onFocus={() => setTip(clip)}
              onBlur={() => setTip((current) => (current?.index === clip.index ? null : current))}
              onClick={() => onPick(clip.index)}
              aria-label={`${clip.title || "Clip"}, ${tc(start)} to ${tc(end)}`}
              aria-current={active === clip.index ? "true" : undefined}
            >
              {shown ? (
                <span className={"tip " + align} role="tooltip">
                  <strong>{clip.title || "Clip"}</strong>
                  <span className="nums">{tc(start)}–{tc(end)}</span>
                </span>
              ) : null}
            </button>
          );
        })}
      </div>
      <p className="timeline-caption">Source <span className="nums">{tc(total)}</span></p>
    </div>
  );
}
