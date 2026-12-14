import { useEffect, useState } from "react";
import { inkFor } from "../format.js";

const WORDS = ["This", "is", "the", "moment", "everyone", "will", "share"];

export default function SubtitlePreview({ highlight, fontSize, upper }) {
  const [index, setIndex] = useState(2);
  useEffect(() => {
    const timer = setInterval(() => setIndex((n) => (n + 1) % WORDS.length), 720);
    return () => clearInterval(timer);
  }, []);

  const size = Math.max(12, Math.round((Number(fontSize) || 80) * 0.16));
  const color = highlight || "#FFD60A";

  return (
    <div className="sub-preview" aria-hidden="true">
      <div className="sub-preview-screen">
        <p style={{ fontSize: size, textTransform: upper ? "uppercase" : "none" }}>
          {WORDS.map((word, i) => (
            <span
              key={word}
              className={i === index ? "hl" : ""}
              style={i === index ? { background: color, color: inkFor(color) } : undefined}
            >
              {word}{" "}
            </span>
          ))}
        </p>
      </div>
    </div>
  );
}
