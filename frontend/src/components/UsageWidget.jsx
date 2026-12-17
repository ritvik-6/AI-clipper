function count(value) {
  return Number(value || 0).toLocaleString();
}

export default function UsageWidget({ usage }) {
  if (!usage) return null;
  const today = Number(usage.today) || 0;
  const total = Number(usage.total) || 0;
  const calls = Number(usage.calls) || 0;
  const limit = Number(usage.daily_limit) || 0;
  const ratio = limit > 0 ? Math.min(1, today / limit) : 0;

  return (
    <section className="usage-widget" aria-label="Token usage">
      <div className="usage-heading">
        <span>Tokens today</span>
        <strong className="nums">{count(today)}</strong>
      </div>
      {limit > 0 ? (
        <>
          <div
            className="usage-meter"
            role="progressbar"
            aria-label="Daily token usage"
            aria-valuemin={0}
            aria-valuemax={limit}
            aria-valuenow={Math.min(today, limit)}
          >
            <i style={{ transform: `scaleX(${ratio})` }} />
          </div>
          <p className="usage-meta nums">{count(Math.max(0, limit - today))} remaining today</p>
        </>
      ) : null}
      <p className="usage-meta nums">{count(total)} total · {count(calls)} calls</p>
    </section>
  );
}
