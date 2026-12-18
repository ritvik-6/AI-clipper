import { useCallback, useEffect, useState } from "react";
import { deleteJob, getConfig, getJobs, postJob, retryJob } from "../api.js";

export function useJobs() {
  const [jobs, setJobs] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [config, setConfig] = useState(null);

  const refresh = useCallback(() => {
    getJobs()
      .then((data) => setJobs(Array.isArray(data) ? data : []))
      .catch(() => {});
  }, []);

  useEffect(() => {
    refresh();
    let alive = true;
    getConfig().then((data) => { if (alive) setConfig(data); }).catch(() => {});
    const timer = setInterval(refresh, 1500);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, [refresh]);

  const upsert = useCallback((job) => {
    if (!job?.id) return;
    setJobs((prev) => {
      const index = prev.findIndex((item) => item.id === job.id);
      if (index === -1) return [job, ...prev];
      const next = prev.slice();
      next[index] = { ...prev[index], ...job };
      return next;
    });
  }, []);

  const remove = useCallback(async (id) => {
    setJobs((prev) => prev.filter((item) => item.id !== id));
    setSelectedId((current) => (current === id ? null : current));
    try {
      await deleteJob(id);
    } catch {
      refresh();
    }
  }, [refresh]);

  const create = useCallback((formData, onProgress, onUploaded) => postJob(formData, onProgress, onUploaded), []);
  const retry = useCallback((id, options) => retryJob(id, options), []);

  const job = jobs.find((item) => item.id === selectedId) || null;

  return { jobs, job, selectedId, setSelectedId, config, refresh, upsert, remove, create, retry };
}
