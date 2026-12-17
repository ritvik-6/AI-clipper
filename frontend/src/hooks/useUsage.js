import { useEffect, useState } from "react";
import { getUsage } from "../api.js";

export function useUsage() {
  const [usage, setUsage] = useState(null);

  useEffect(() => {
    let alive = true;
    const refresh = () => {
      getUsage().then((data) => {
        if (alive) setUsage(data);
      }).catch(() => {});
    };
    refresh();
    const timer = setInterval(refresh, 1500);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  return usage;
}
