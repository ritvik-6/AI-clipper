import { useEffect, useRef, useState } from "react";

/**
 * Ease the displayed value toward `target` so 1.5s poll steps glide instead of jumping.
 * For a given resetKey the value never moves backwards. A new key (new job or stage) snaps.
 * Reduced motion snaps straight to the target. The loop only runs while it is catching up.
 */
export function useGlide(target, resetKey, reduced) {
  const next = clamp01(target);
  const [value, setValue] = useState(next);
  const shown = useRef(next);
  const goal = useRef(next);
  const key = useRef(resetKey);

  useEffect(() => {
    const incoming = clamp01(target);
    if (key.current !== resetKey) {
      key.current = resetKey;
      shown.current = incoming;
      goal.current = incoming;
      setValue(incoming);
      return undefined;
    }
    goal.current = Math.max(goal.current, incoming);
    if (reduced) {
      shown.current = goal.current;
      setValue(goal.current);
      return undefined;
    }
    let frame = 0;
    let last = performance.now();
    const tick = (now) => {
      const dt = Math.min(48, now - last);
      last = now;
      const diff = goal.current - shown.current;
      if (diff < 0.0008) {
        if (shown.current !== goal.current) {
          shown.current = goal.current;
          setValue(goal.current);
        }
        return;
      }
      const k = 1 - Math.exp(-dt / 280);
      shown.current += diff * k;
      setValue(shown.current);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [target, resetKey, reduced]);

  return value;
}

function clamp01(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  return Math.min(1, Math.max(0, n));
}
