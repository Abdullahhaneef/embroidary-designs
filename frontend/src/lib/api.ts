const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export type JobStatus =
  | "uploaded"
  | "cleaning"
  | "segmenting"
  | "stitching"
  | "preview_ready"
  | "exporting"
  | "completed"
  | "failed";

export type JobSettings = {
  width_in: number;
  height_in?: number | null;
  fabric: string;
  mode: "patch" | "direct";
};

export type JobStatusResponse = {
  job_id: string;
  status: JobStatus;
  progress: number;
  message: string;
  error?: string | null;
  settings?: JobSettings | null;
  source_filename?: string | null;
};

export type PreviewPayload = {
  job_id: string;
  width_mm: number;
  height_mm: number;
  color_stops: string[];
  paths: { color: string; points: number[][] }[];
  region_count: number;
  stitch_count: number;
};

export async function createJob(file: File, settings: JobSettings): Promise<{ job_id: string }> {
  const body = new FormData();
  body.append("file", file);
  body.append("width_in", String(settings.width_in));
  if (settings.height_in) body.append("height_in", String(settings.height_in));
  body.append("fabric", settings.fabric);
  body.append("mode", settings.mode);

  const res = await fetch(`${API_BASE}/api/jobs`, { method: "POST", body });
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(detail || "Failed to create job");
  }
  return res.json();
}

export async function getJob(jobId: string): Promise<JobStatusResponse> {
  const res = await fetch(`${API_BASE}/api/jobs/${jobId}`, { cache: "no-store" });
  if (!res.ok) throw new Error("Failed to fetch job status");
  return res.json();
}

export async function getPreview(jobId: string): Promise<PreviewPayload> {
  const res = await fetch(`${API_BASE}/api/jobs/${jobId}/preview`, { cache: "no-store" });
  if (!res.ok) throw new Error("Preview not ready");
  return res.json();
}

export function designUrl(jobId: string) {
  return `${API_BASE}/api/jobs/${jobId}/design.json`;
}

export function dstUrl(jobId: string) {
  return `${API_BASE}/api/jobs/${jobId}/export.dst`;
}

export function pesUrl(jobId: string) {
  return `${API_BASE}/api/jobs/${jobId}/export.pes`;
}

export function bundleUrl(jobId: string) {
  return `${API_BASE}/api/jobs/${jobId}/export.zip`;
}
