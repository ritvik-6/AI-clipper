import { splitError } from "../format.js";

export default function ErrorBox({ error, onRetry, busy }) {
  const { headline, details } = splitError(error);
  return (
    <section className="errbox" role="alert">
      <div className="errbox-copy">
        <h3>Couldn’t finish this project</h3>
        <p>{headline}</p>
        {details ? (
          <details className="err-details">
            <summary>Details</summary>
            <pre>{details}</pre>
          </details>
        ) : null}
      </div>
      <button type="button" className="primary" onClick={onRetry} disabled={busy}>
        {busy ? "Retrying…" : "Retry"}
      </button>
    </section>
  );
}
