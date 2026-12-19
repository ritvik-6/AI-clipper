async function readError(response) {
  let body = {};
  try { body = await response.json(); } catch { /* non-JSON error page */ }
  const detail = body?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item) => item?.msg || item).filter(Boolean).join(" ");
  }
  return response.statusText || "Request failed";
}

export async function api(url, opts) {
  const response = await fetch(url, opts);
  if (!response.ok) throw new Error(await readError(response));
  return response.json();
}

export const getJobs = () => api("/api/jobs");
export const getConfig = () => api("/api/config");
export const getUsage = () => api("/api/usage");
export const getAnalytics = (days = 30) => api(`/api/analytics?days=${days}`);
export const getStorage = (days = 30) => api(`/api/storage?days=${days}`);
export const saveStorage = (retentionDays) => api("/api/storage", {
  method: "PUT",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ retention_days: retentionDays }),
});

export function retryJob(id, opts) {
  return api(`/api/jobs/${id}/retry`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(opts || null),
  });
}

export const deleteJob = (id) => api(`/api/jobs/${id}`, { method: "DELETE" });
export const makeStory = (id) => api(`/api/jobs/${id}/story`, { method: "POST" });

/** POST /api/jobs with upload progress. Same multipart fields as before: file or url, plus options. */
export function postJob(formData, onProgress, onUploaded) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    const file = formData.get("file");
    const query = file ? new URLSearchParams({ filename: file.name, options: formData.get("options") || "{}" }) : null;
    xhr.open("POST", query ? `/api/jobs/upload?${query}` : "/api/jobs");
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && onProgress) onProgress(event.loaded / event.total);
    };
    xhr.upload.onload = () => onUploaded?.();
    xhr.onload = () => {
      let body = {};
      try { body = JSON.parse(xhr.responseText || "{}"); } catch { /* ignore */ }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(body);
        return;
      }
      const detail = body?.detail;
      const message = typeof detail === "string" && detail.trim()
        ? detail
        : (xhr.statusText || "Upload failed");
      reject(new Error(message));
    };
    xhr.onerror = () => reject(new Error("Upload failed. Check your connection and try again."));
    xhr.onabort = () => reject(new Error("Upload cancelled."));
    xhr.send(file || formData);
  });
}
