export const STAGES = [
  {
    id: "download",
    label: "Fetch video",
    known: false,
    lines: ["Fetching the source…", "Bringing the video over…", "Checking the file…"],
  },
  {
    id: "transcribe",
    label: "Transcribe speech",
    known: true,
    lines: ["Listening closely…", "Catching every word…", "Mapping timestamps…"],
  },
  {
    id: "analyze",
    label: "Find the best moments",
    known: false,
    lines: ["Reading the whole transcript…", "Hunting for strong hooks…", "Scoring the best moments…"],
  },
  {
    id: "render",
    label: "Cut and caption clips",
    known: true,
    lines: ["Cutting the clips…", "Framing for vertical…", "Burning in captions…"],
  },
];

/**
 * Stage weights sum to 1. Download is 10%, transcribe 40%, analyze 15%, render 35%.
 * File uploads skip download; the remaining weights are scaled so they still sum to 1.
 * Only transcribe and render have a real in-stage fraction. Download and analyze
 * contribute nothing until the stage completes, so the ring does not invent a percent.
 */
const WEIGHTS = [
  ["download", 0.1],
  ["transcribe", 0.4],
  ["analyze", 0.15],
  ["render", 0.35],
];

export function visibleStages(sourceType) {
  if (sourceType === "file") return STAGES.filter((stage) => stage.id !== "download");
  return STAGES;
}

export function overallTarget(job) {
  if (!job) return 0;
  if (job.status === "done") return 1;
  if (job.status === "queued") return 0;
  const file = job.source_type === "file";
  const stages = WEIGHTS.filter(([id]) => !(file && id === "download"));
  const sum = stages.reduce((total, [, weight]) => total + weight, 0) || 1;
  let completed = 0;
  for (const [id, weight] of stages) {
    const share = weight / sum;
    if (id !== job.stage) {
      completed += share;
      continue;
    }
    const meta = STAGES.find((stage) => stage.id === id);
    const fraction = (job.progress_known ?? meta?.known) ? clamp01(job.progress) : 0;
    return completed + share * fraction;
  }
  return 0;
}

export function stageTarget(job) {
  if (!job) return 0;
  const meta = STAGES.find((stage) => stage.id === job.stage);
  if (!(job.progress_known ?? meta?.known)) return 0;
  if (job.status === "done") return 1;
  return clamp01(job.progress);
}

export function stageStatus(job, stageId) {
  const stages = visibleStages(job?.source_type);
  const index = stages.findIndex((stage) => stage.id === stageId);
  const current = stages.findIndex((stage) => stage.id === job?.stage);
  if (job?.status === "done") return "done";
  if (job?.status === "error" && index === current) return "fail";
  if (current > -1 && index < current) return "done";
  if (job?.status === "running" && index === current) return "active";
  return "pending";
}

function clamp01(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  return Math.min(1, Math.max(0, n));
}
