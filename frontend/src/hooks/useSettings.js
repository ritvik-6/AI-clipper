import { useEffect, useState } from "react";

export const DEFAULTS = {
  clips: 5,
  min_len: 25,
  max_len: 60,
  whisper: "small",
  mode: "blur",
  provider: "groq",
  llm: "",
  upper: true,
  highlight: "#FFD60A",
  font_size: 80,
};

export const SWATCHES = ["#FFD60A", "#3446FF", "#FF5C8A", "#2ED573", "#FFFFFF"];

export function useSettings() {
  const [settings, setSettings] = useState(() => {
    try {
      const saved = JSON.parse(localStorage.getItem("settings") || "null");
      if (!saved || typeof saved !== "object") return DEFAULTS;
      return { ...DEFAULTS, ...saved };
    } catch {
      return DEFAULTS;
    }
  });

  useEffect(() => {
    try { localStorage.setItem("settings", JSON.stringify(settings)); } catch { /* private mode / quota */ }
  }, [settings]);

  const setSetting = (key, value) => setSettings((prev) => ({ ...prev, [key]: value }));
  return [settings, setSetting];
}
