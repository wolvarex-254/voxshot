export type JobType = "speech" | "transcribe";
export type JobStatus = "queued" | "running" | "completed" | "failed";

export interface Segment {
  start: number;
  end: number;
  text: string;
}

export interface Job {
  id: string;
  type: JobType;
  status: JobStatus;
  createdAt: string;
  updatedAt: string;
  language: string | null;
  durationSeconds: number | null;
  textPreview: string | null;
  transcript: string | null;
  segments: Segment[];
  fileUrl: string | null;
  downloadName: string | null;
  error: string | null;
}

const SESSION_KEY = "voxshot-session";

export function sessionToken(): string {
  let token = localStorage.getItem(SESSION_KEY);
  if (!token || token.length < 16) {
    token =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `vox-${Date.now()}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
    localStorage.setItem(SESSION_KEY, token);
  }
  return token;
}

function headers(extra: Record<string, string> = {}): Record<string, string> {
  return { "X-VoxShot-Session": sessionToken(), ...extra };
}

async function parseError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    return data.error || data.detail || `Request failed (${res.status})`;
  } catch {
    return `Request failed (${res.status})`;
  }
}

export async function createSpeechJob(form: FormData): Promise<Job> {
  const res = await fetch("/api/speech", { method: "POST", headers: headers(), body: form });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function createTranscribeJob(form: FormData): Promise<Job> {
  const res = await fetch("/api/transcribe", { method: "POST", headers: headers(), body: form });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function listJobs(): Promise<Job[]> {
  const res = await fetch("/api/jobs", { headers: headers() });
  if (!res.ok) throw new Error(await parseError(res));
  const data = await res.json();
  return Array.isArray(data) ? data : data.jobs || [];
}

export async function deleteJob(id: string): Promise<void> {
  const res = await fetch(`/api/jobs/${encodeURIComponent(id)}`, {
    method: "DELETE",
    headers: headers(),
  });
  if (!res.ok) throw new Error(await parseError(res));
}

export async function fetchJobAudio(job: Job): Promise<string> {
  const res = await fetch(job.fileUrl || `/api/jobs/${encodeURIComponent(job.id)}/file`, {
    headers: headers(),
  });
  if (!res.ok) throw new Error(await parseError(res));
  const blob = await res.blob();
  return URL.createObjectURL(blob);
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

export function srtTime(seconds: number): string {
  const ms = Math.max(0, Math.round(seconds * 1000));
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  const milli = ms % 1000;
  const pad = (n: number, w = 2) => String(n).padStart(w, "0");
  return `${pad(h)}:${pad(m)}:${pad(s)},${pad(milli, 3)}`;
}

export function toSrt(segments: Segment[]): string {
  return segments
    .map((seg, i) => `${i + 1}\n${srtTime(seg.start)} --> ${srtTime(seg.end)}\n${seg.text.trim()}\n`)
    .join("\n");
}
