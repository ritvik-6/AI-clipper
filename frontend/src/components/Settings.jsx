import { SWATCHES } from "../hooks/useSettings.js";
import SubtitlePreview from "./SubtitlePreview.jsx";

const PROVIDERS = ["groq", "ollama", "anthropic"];
const WHISPER = ["tiny", "base", "small", "medium", "large-v3"];

export default function Settings({ s, setS }) {
  const providers = PROVIDERS.includes(s.provider) ? PROVIDERS : [...PROVIDERS, s.provider];
  return (
    <div className="settings">
      <section className="set-section">
        <h3>Clips</h3>
        <label>
          How many
          <span className="set-value nums">{s.clips}</span>
          <input
            type="range"
            min="1"
            max="15"
            value={s.clips}
            onChange={(e) => setS("clips", +e.target.value)}
          />
        </label>
        <div className="row">
          <label>Shortest, seconds
            <input type="number" value={s.min_len} onChange={(e) => setS("min_len", +e.target.value)} />
          </label>
          <label>Longest, seconds
            <input type="number" value={s.max_len} onChange={(e) => setS("max_len", +e.target.value)} />
          </label>
        </div>
        <p className="hint">Length limits are soft. The model can step outside them when a moment needs it.</p>
      </section>

      <section className="set-section">
        <h3>Framing</h3>
        <div className="frame-choices" role="radiogroup" aria-label="Framing">
          <button
            type="button"
            role="radio"
            aria-checked={s.mode === "blur"}
            className={s.mode === "blur" ? "frame-card on" : "frame-card"}
            onClick={() => setS("mode", "blur")}
          >
            <span className="diagram blur" aria-hidden="true">
              <span className="diagram-blur" />
              <span className="diagram-phone" />
            </span>
            <span className="frame-copy">
              <strong>Blurred background</strong>
              <small>The full frame stays, with the sides filled by a soft blur.</small>
            </span>
          </button>
          <button
            type="button"
            role="radio"
            aria-checked={s.mode === "crop"}
            className={s.mode === "crop" ? "frame-card on" : "frame-card"}
            onClick={() => setS("mode", "crop")}
          >
            <span className="diagram crop" aria-hidden="true">
              <span className="diagram-wide" />
              <span className="diagram-window" />
            </span>
            <span className="frame-copy">
              <strong>Center crop</strong>
              <small>A tight vertical window, cut from the middle of the frame.</small>
            </span>
          </button>
        </div>
      </section>

      <section className="set-section">
        <h3>Subtitles</h3>
        <div className="sub-layout">
          <div className="sub-controls">
            <label className="check">
              <input type="checkbox" checked={!!s.upper} onChange={(e) => setS("upper", e.target.checked)} />
              Uppercase
            </label>
            <div>
              <span className="field-label" id="highlight-label">Highlight color</span>
              <div className="swatches" role="radiogroup" aria-labelledby="highlight-label">
                {SWATCHES.map((color) => (
                  <button
                    key={color}
                    type="button"
                    role="radio"
                    aria-checked={s.highlight === color}
                    aria-label={color}
                    className={s.highlight === color ? "swatch on" : "swatch"}
                    style={{ background: color }}
                    onClick={() => setS("highlight", color)}
                  />
                ))}
              </div>
            </div>
            <label>
              Size
              <span className="set-value nums">{s.font_size}</span>
              <input
                type="range"
                min="40"
                max="140"
                value={s.font_size}
                onChange={(e) => setS("font_size", +e.target.value)}
              />
            </label>
          </div>
          <SubtitlePreview highlight={s.highlight} fontSize={s.font_size} upper={!!s.upper} />
        </div>
      </section>

      <details className="advanced">
        <summary>Advanced</summary>
        <div className="fold">
          <div className="fold-inner">
            <label>Whisper model
              <select value={s.whisper} onChange={(e) => setS("whisper", e.target.value)}>
                {(WHISPER.includes(s.whisper) ? WHISPER : [...WHISPER, s.whisper]).map((model) => (
                  <option key={model}>{model}</option>
                ))}
              </select>
            </label>
            <label>Provider
              <select value={s.provider} onChange={(e) => setS("provider", e.target.value)}>
                {providers.map((model) => <option key={model}>{model}</option>)}
              </select>
            </label>
            <label>LLM model
              <input
                value={s.llm}
                placeholder="Blank uses the server default"
                onChange={(e) => setS("llm", e.target.value)}
              />
            </label>
          </div>
        </div>
      </details>
    </div>
  );
}
