import { useEffect, useState } from "react";
import { getAnalytics } from "../api.js";

const EMPTY = { summary: { tokens: 0, credits: 0, calls: 0, input_tokens: 0, output_tokens: 0, today_tokens: 0, today_credits: 0 },
  daily: [], monthly: [], tasks: [], models: [], videos: [] };
const TASK_NAMES = { finder: "Finding candidates", critic: "Scoring clips", story: "Planning story", other: "Other", historical: "Historical · task unknown" };
const STAGE_NAMES = { download: "Download", transcribe: "Transcription", analyze: "Analysis", render: "Rendering" };

function duration(value) {
  if (value == null || !Number.isFinite(Number(value))) return "Not recorded";
  const seconds = Number(value);
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)}s`;
  const whole = Math.round(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  return `${hours ? `${hours}h ` : ""}${minutes}m ${whole % 60}s`;
}

function RunDetails({ runs }) {
  if (!runs?.length) return null;
  return (
    <details className="analytics-run-details">
      <summary>Processing details</summary>
      {runs.map((run, index) => (
        <div className="analytics-run" key={`${run.started_at}-${index}`}>
          <strong>Run {index + 1} · {duration(run.processing_seconds)}{run.status === "error" ? " · Failed" : ""}</strong>
          <p>{Object.entries(run.stage_seconds || {}).map(([stage, seconds]) => `${STAGE_NAMES[stage] || stage}: ${duration(seconds)}`).join(" · ")}</p>
          {(run.clips || []).length ? (
            <ul>{run.clips.map((clip, clipIndex) => (
              <li key={clip.index ?? clipIndex}>Clip {clip.index ?? clipIndex + 1}: {clip.title || "Untitled"} · {duration(clip.render_seconds)}</li>
            ))}</ul>
          ) : <p>No completed clips recorded.</p>}
        </div>
      ))}
    </details>
  );
}

function number(value) {
  return Number(value || 0).toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function dateLabel(value, options) {
  const date = value.length === 7 ? `${value}-01` : value;
  return new Date(`${date}T00:00:00Z`).toLocaleDateString(undefined, options);
}

function InfoButton({ rule }) {
  const explanation = `${rule || "100 tokens = 1 credit"}. Credits measure token usage; they are not money.`;
  return (
    <button className="analytics-info" type="button" aria-label={explanation} title={explanation}>
      i
    </button>
  );
}

function EmptyState({ children = "Usage will appear here after the next video job." }) {
  return <p className="analytics-empty">{children}</p>;
}

function TaskBreakdown({ items }) {
  if (!items.length) return <EmptyState>Detailed task records start with new model calls.</EmptyState>;
  const max = Math.max(...items.map((item) => item.tokens), 1);
  return (
    <div className="analytics-rank-list">
      {items.map((item) => (
        <div className="analytics-rank" key={item.task}>
          <div className="analytics-rank-label">
            <strong>{TASK_NAMES[item.task] || item.task}</strong>
            <span>{number(item.credits)} credits · {number(item.tokens)} tokens</span>
          </div>
          <div className="analytics-track" aria-hidden="true">
            <i style={{ width: `${Math.max(2, (item.tokens / max) * 100)}%` }} />
          </div>
        </div>
      ))}
    </div>
  );
}

function DailyChart({ items }) {
  if (!items.length) return <EmptyState />;
  const max = Math.max(...items.map((item) => item.tokens), 1);
  return (
    <div className="analytics-daily" role="list" aria-label="Daily token usage">
      {items.map((item) => {
        const height = Math.max(3, (item.tokens / max) * 100);
        const monthly = item.date.length === 7;
        return (
          <div className="analytics-day" role="listitem" key={item.date}
               aria-label={`${dateLabel(item.date, monthly ? { month: "long", year: "numeric" } : { month: "short", day: "numeric" })}: ${number(item.tokens)} tokens`}>
            <div className="analytics-day-bar" title={`${number(item.tokens)} tokens · ${number(item.credits)} credits`}>
              <i style={{ height: `${height}%` }} />
            </div>
            <span>{dateLabel(item.date, monthly ? { month: "short" } : { day: "numeric" })}</span>
          </div>
        );
      })}
    </div>
  );
}

export default function AnalyticsPage() {
  const [days, setDays] = useState(0);
  const [data, setData] = useState(EMPTY);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    getAnalytics(days).then((result) => {
      if (active) setData(result);
    }).catch((requestError) => {
      if (active) setError(requestError.message || "Could not load token analytics.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [days]);

  const summary = data.summary || EMPTY.summary;
  const videos = data.videos || [];
  const chartItems = days === 0 || days === 365 ? data.monthly || [] : data.daily || [];

  return (
    <div className="analytics-page">
      <header className="analytics-topbar">
        <a className="analytics-brand" href="/">AI Clipper</a>
        <a className="analytics-back" href="/">← Back to projects</a>
      </header>
      <main className="analytics-main">
        <div className="analytics-heading-row">
          <div>
            <p className="analytics-eyebrow">LOCAL DEVELOPER VIEW</p>
            <h1>Token analytics</h1>
            <p className="analytics-lede">Review token usage and processing times for each video job.</p>
          </div>
          <label className="analytics-period">
            <span>Time range</span>
            <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
              <option value={0}>All time</option>
              <option value={7}>Last 7 days</option>
              <option value={30}>Last 30 days</option>
              <option value={90}>Last 90 days</option>
              <option value={365}>Last 12 months</option>
            </select>
          </label>
        </div>

        {error ? <div className="analytics-error" role="alert">{error}</div> : null}

        <section className="analytics-metrics" aria-label="Usage totals">
          <article className="analytics-metric analytics-credit-card">
            <span className="analytics-metric-label">Lifetime credits <InfoButton rule={data.credit_rule} /></span>
            <strong>{loading ? "—" : number(summary.credits)}</strong>
            <small>Across all recorded usage</small>
          </article>
          <article className="analytics-metric">
            <span className="analytics-metric-label">Lifetime tokens</span>
            <strong>{loading ? "—" : number(summary.tokens)}</strong>
            <small>{number(summary.input_tokens)} in · {number(summary.output_tokens)} out · {number(summary.calls)} calls</small>
          </article>
          <article className="analytics-metric">
            <span className="analytics-metric-label">Tokens today</span>
            <strong>{loading ? "—" : number(summary.today_tokens)}</strong>
            <small>{number(summary.today_credits)} credits today</small>
          </article>
        </section>

        {loading ? <p className="analytics-loading" role="status">Loading usage…</p> : null}

        <section className="analytics-grid">
          <article className="analytics-panel analytics-trend-panel">
            <div className="analytics-panel-head">
              <div><h2>Usage over time</h2><p>{days === 0 || days === 365 ? "Monthly token history" : "Daily token history"}</p></div>
              <span className="analytics-unit">TOKENS</span>
            </div>
            <DailyChart items={chartItems} />
          </article>
          <article className="analytics-panel">
            <div className="analytics-panel-head">
              <div><h2>Usage by task</h2><p>Where the model work happens</p></div>
            </div>
            <TaskBreakdown items={data.tasks || []} />
          </article>
        </section>

        <section className="analytics-panel analytics-model-panel">
          <div className="analytics-panel-head">
            <div><h2>Usage by model</h2><p>Token volume and calls per provider/model</p></div>
          </div>
          {(data.models || []).length ? (
            <div className="analytics-models">
              {data.models.map((item) => (
                <div className="analytics-model-row" key={`${item.provider}-${item.model}`}>
                  <div><strong>{item.model}</strong><span>{item.provider}</span></div>
                  <strong>{number(item.credits)} credits</strong>
                  <small>{number(item.tokens)} tokens · {number(item.calls)} calls</small>
                </div>
              ))}
            </div>
          ) : <EmptyState>Detailed model records start with new model calls.</EmptyState>}
        </section>

        <section className="analytics-panel analytics-video-panel">
          <div className="analytics-panel-head">
            <div><h2>Usage per video</h2><p>Highest token use first · expand a project for timing details</p></div>
            <span className="analytics-unit">{videos.length} JOBS</span>
          </div>
          {videos.length ? (
            <div className="analytics-table-wrap">
              <table className="analytics-table">
                <thead><tr><th scope="col">Video</th><th scope="col">Top task</th><th scope="col">Clips made</th><th scope="col">Last run time</th><th scope="col">Tokens</th><th scope="col">Credits</th><th scope="col">Calls</th></tr></thead>
                <tbody>
                  {videos.map((video) => (
                    <tr key={video.job_id}>
                      <th scope="row"><span>{video.name}</span>{video.created ? <small>{new Date(video.created * 1000).toLocaleDateString()}</small> : null}<RunDetails runs={video.runs} /></th>
                      <td>{TASK_NAMES[video.top_task] || video.top_task}</td>
                      <td className="nums">{video.runs?.length ? video.runs.reduce((total, run) => total + (run.clips?.length || 0), 0) : number(video.clip_count)}</td>
                      <td className="nums">{duration(video.processing_seconds)}</td>
                      <td className="nums">{number(video.tokens)}</td>
                      <td className="nums">{number(video.credits)}</td>
                      <td className="nums">{video.calls ? number(video.calls) : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <EmptyState />}
        </section>
        <p className="analytics-footnote">Processing time excludes upload and queue time. Clip render times can overlap when clips render together. Older projects have no recorded timings. Lifetime and daily totals include past usage; task and model breakdowns require recorded calls.</p>
      </main>
    </div>
  );
}
