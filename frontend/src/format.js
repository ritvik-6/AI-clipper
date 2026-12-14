export function ago(t) {
  const n = Number(t);
  if (!Number.isFinite(n)) return "";
  const s = Math.max(0, Date.now() / 1000 - n);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export function tc(value) {
  const n = Math.max(0, Number(value) || 0);
  const total = Math.floor(n);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function num(x) {
  return Number(x || 0).toLocaleString();
}

export function formatBytes(bytes) {
  const n = Number(bytes) || 0;
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB"];
  let value = n / 1024;
  let i = 0;
  while (value >= 1024 && i < units.length - 1) {
    value /= 1024;
    i += 1;
  }
  return `${value.toFixed(value >= 10 ? 0 : 1)} ${units[i]}`;
}

export function splitError(raw) {
  const text = String(raw || "").trim();
  if (!text) {
    return { headline: "Something went wrong before the clips were ready.", details: "" };
  }
  const traceAt = text.search(/\bTraceback \(most recent call last\)|\n\s+at\s+/);
  if (traceAt >= 0) {
    const headline = text.slice(0, traceAt).trim();
    return {
      headline: headline || "Something went wrong before the clips were ready.",
      details: text.slice(traceAt).trim(),
    };
  }
  const dot = text.indexOf(". ");
  if (dot > 12 && text.length - dot > 48) {
    return { headline: text.slice(0, dot + 1).trim(), details: text.slice(dot + 2).trim() };
  }
  if (text.length > 220) {
    return { headline: `${text.slice(0, 180).trim()}…`, details: text };
  }
  return { headline: text, details: "" };
}

export function inkFor(hex) {
  const h = String(hex || "").replace("#", "");
  if (h.length < 6) return "#15171D";
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  if (![r, g, b].every((n) => Number.isFinite(n))) return "#15171D";
  const l = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255;
  return l > 0.62 ? "#15171D" : "#FFFFFF";
}

export function validateUrl(value) {
  const v = value.trim();
  if (!v) return "";
  if (!/^https?:\/\//i.test(v)) return "Use a link that starts with http:// or https://.";
  try {
    const url = new URL(v);
    if (!url.hostname || !url.hostname.includes(".")) {
      return "That doesn’t look like a full link yet.";
    }
    return "";
  } catch {
    return "Paste a full link, like https://youtube.com/watch?v=…";
  }
}
