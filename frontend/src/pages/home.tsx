import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "wouter";
import { useToast } from "@/hooks/use-toast";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Textarea } from "@/components/ui/textarea";
import AudioPlayer from "@/components/audio-player";
import {
  Loader2, Download, AlertCircle, Play, Layers, Copy, Check, Zap, Code2,
  AudioLines, FileText, Trash2, Github, Mic, Square, Upload, X, Clock3,
} from "lucide-react";
import {
  Job, createSpeechJob, createTranscribeJob, deleteJob, downloadBlob,
  fetchJobAudio, listJobs, toSrt,
} from "@/lib/api";

const API_BASE = `${window.location.origin}/api`;

const ALL_ENDPOINTS = [
  { method: "POST", path: "/speech", params: "", desc: "Clone voice (accent kept) → speech job" },
  { method: "POST", path: "/transcribe", params: "", desc: "Audio → transcript job" },
  { method: "GET", path: "/jobs", params: "", desc: "List your jobs" },
  { method: "GET", path: "/jobs/:id", params: "", desc: "Get one job" },
  { method: "GET", path: "/jobs/:id/file", params: "", desc: "Download generated audio" },
  { method: "DELETE", path: "/jobs/:id", params: "", desc: "Delete a job" },
  { method: "GET", path: "/health", params: "", desc: "Service health" },
];

function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        navigator.clipboard.writeText(text);
        setCopied(true);
        setTimeout(() => setCopied(false), 1800);
      }}
      className={`inline-flex items-center gap-1.5 text-[13px] font-mono px-2.5 py-1.5 rounded border transition-all ${
        copied
          ? "border-primary/60 text-primary bg-primary/10"
          : "border-border text-muted-foreground hover:border-primary/40 hover:text-primary hover:bg-primary/5"
      }`}
    >
      {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
      {copied ? "Copied" : label}
    </button>
  );
}

function EndpointRefRow({ method, path, desc }: { method: string; path: string; desc: string }) {
  return (
    <div className="flex flex-col sm:flex-row sm:items-center gap-2 py-3 border-b border-border/50 last:border-0 group">
      <span className={`text-[13px] font-mono font-bold px-2 py-0.5 rounded shrink-0 w-16 text-center ${
        method === "POST" ? "bg-primary/20 text-primary" : method === "DELETE" ? "bg-destructive/15 text-destructive" : "bg-primary/10 text-primary/80"
      }`}>
        {method}
      </span>
      <code className="text-sm font-mono text-foreground/80 flex-1 truncate">
        <span className="text-muted-foreground">{API_BASE}</span>
        <span className="text-primary">{path}</span>
      </code>
      <div className="flex items-center gap-2 shrink-0">
        <span className="text-[13px] text-muted-foreground hidden lg:inline">{desc}</span>
        <div className="sm:opacity-0 sm:group-hover:opacity-100 transition-opacity">
          <CopyButton text={`${API_BASE}${path}`} />
        </div>
      </div>
    </div>
  );
}

function formatBytes(n: number) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(sec: number | null | undefined) {
  if (sec == null || !Number.isFinite(sec)) return null;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
}

interface AudioPickerProps {
  id: string;
  label: string;
  hint: string;
  file: File | null;
  onFile: (f: File | null) => void;
  maxSeconds: number;
  recordLabel: string;
  onError: (msg: string) => void;
}

function AudioPicker({ id, label, hint, file, onFile, maxSeconds, recordLabel, onError }: AudioPickerProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [dragOver, setDragOver] = useState(false);
  const [duration, setDuration] = useState<number | null>(null);
  const previewUrl = useMemo(() => (file ? URL.createObjectURL(file) : null), [file]);

  useEffect(() => () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, [previewUrl]);
  useEffect(() => () => { if (timerRef.current) window.clearInterval(timerRef.current); }, []);

  const pick = (f: File | null) => {
    setDuration(null);
    onFile(f);
  };

  const stopRecording = useCallback(() => {
    if (timerRef.current) window.clearInterval(timerRef.current);
    timerRef.current = null;
    recorderRef.current?.stop();
  }, []);

  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg"]
        .find((m) => typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(m));
      const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      chunksRef.current = [];
      recorder.ondataavailable = (e) => { if (e.data.size) chunksRef.current.push(e.data); };
      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        setRecording(false);
        const type = recorder.mimeType || "audio/webm";
        const ext = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
        pick(new File(chunksRef.current, `recording-${Date.now()}.${ext}`, { type }));
      };
      recorderRef.current = recorder;
      recorder.start();
      setRecording(true);
      setElapsed(0);
      const started = Date.now();
      timerRef.current = window.setInterval(() => {
        const sec = Math.floor((Date.now() - started) / 1000);
        setElapsed(sec);
        if (sec >= maxSeconds) stopRecording();
      }, 250);
    } catch {
      onError("Microphone access was blocked. Allow mic permission or upload a file instead.");
    }
  };

  return (
    <div>
      <Label htmlFor={id} className="text-[13px] uppercase tracking-widest font-mono text-muted-foreground mb-1.5 block">
        {label}
      </Label>
      <div
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          const f = e.dataTransfer.files?.[0];
          if (f) pick(f);
        }}
        className={`bg-background border rounded-lg p-4 transition-colors ${dragOver ? "border-primary/60 bg-primary/5" : "border-border"}`}
      >
        <input
          ref={inputRef}
          id={id}
          type="file"
          accept="audio/*,video/mp4,video/webm,video/quicktime,.mp3,.wav,.m4a,.ogg,.webm,.flac,.mp4"
          className="hidden"
          onClick={(e) => { e.currentTarget.value = ""; }}
          onChange={(e) => pick(e.target.files?.[0] || null)}
        />
        {file ? (
          <div className="space-y-3">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-base font-mono font-semibold truncate" title={file.name}>{file.name}</p>
                <p className="text-[13px] font-mono text-muted-foreground mt-0.5">
                  {formatBytes(file.size)}{duration != null ? ` · ${formatDuration(duration)}` : ""}
                </p>
              </div>
              <button
                type="button"
                onClick={() => pick(null)}
                className="inline-flex items-center gap-1 text-[13px] font-mono text-muted-foreground hover:text-destructive shrink-0"
              >
                <X className="w-4 h-4" /> Clear
              </button>
            </div>
            {previewUrl && (
              <AudioPlayer src={previewUrl} onDuration={(d) => setDuration(d)} />
            )}
          </div>
        ) : (
          <p className="text-base text-muted-foreground">{hint}</p>
        )}
        <div className="flex flex-col sm:flex-row gap-3 mt-4">
          <Button
            type="button"
            variant="secondary"
            className="flex-1 font-mono tracking-wider font-semibold text-sm py-5 border border-border hover:border-primary/40 hover:text-primary"
            onClick={() => inputRef.current?.click()}
            disabled={recording}
          >
            <Upload className="w-4 h-4 mr-2" /> UPLOAD FILE
          </Button>
          {recording ? (
            <Button
              type="button"
              className="flex-1 font-mono tracking-wider font-semibold text-sm py-5 bg-destructive hover:bg-destructive/90 text-destructive-foreground"
              onClick={stopRecording}
            >
              <Square className="w-4 h-4 mr-2" /> STOP · {elapsed}s
              <span className="inline-block w-2 h-2 rounded-full bg-white animate-pulse ml-2" />
            </Button>
          ) : (
            <Button
              type="button"
              variant="secondary"
              className="flex-1 font-mono tracking-wider font-semibold text-sm py-5 border border-border hover:border-primary/40 hover:text-primary"
              onClick={startRecording}
            >
              <Mic className="w-4 h-4 mr-2" /> {recordLabel}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

function JobCard({ job, onDelete, onViewTranscript }: {
  job: Job;
  onDelete: (job: Job) => void;
  onViewTranscript: (job: Job) => void;
}) {
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  const [audioError, setAudioError] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let url: string | null = null;
    if (job.type === "speech" && job.status === "completed" && job.fileUrl) {
      fetchJobAudio(job)
        .then((u) => { url = u; if (!cancelled) setAudioUrl(u); })
        .catch((e) => { if (!cancelled) setAudioError(e instanceof Error ? e.message : "Audio unavailable"); });
    }
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job.id, job.status, job.fileUrl]);

  const downloadAudio = async () => {
    setDownloading(true);
    try {
      const url = audioUrl || (await fetchJobAudio(job));
      const blob = await (await fetch(url)).blob();
      downloadBlob(blob, job.downloadName || `voxshot-${job.id}.wav`);
    } catch {
      setAudioError("Download failed. Try again.");
    } finally {
      setDownloading(false);
    }
  };

  const title = job.type === "speech"
    ? (job.textPreview || "Generated speech")
    : (job.transcript ? job.transcript.slice(0, 90) : "Transcription");
  const duration = formatDuration(job.durationSeconds);

  return (
    <Card className="overflow-hidden bg-card border-border hover:border-primary/30 transition-all duration-200 shadow-md">
      <div className="bg-background border-b border-border p-4 min-h-[104px] flex flex-col justify-center">
        {job.status === "completed" && job.type === "speech" ? (
          audioUrl ? (
            <AudioPlayer src={audioUrl} compact />
          ) : (
            <div className="flex items-center gap-3 text-muted-foreground">
              <Loader2 className="w-5 h-5 animate-spin text-primary" />
              <span className="text-sm font-mono">{audioError || "Loading audio…"}</span>
            </div>
          )
        ) : job.status === "completed" && job.type === "transcribe" ? (
          <p className="text-base leading-relaxed text-foreground/85 line-clamp-3">
            {job.transcript || "Transcript ready."}
          </p>
        ) : job.status === "failed" ? (
          <div className="text-destructive flex items-start gap-2">
            <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
            <span className="text-sm font-mono">{job.error || "Job failed"}</span>
          </div>
        ) : (
          <div className="flex items-center gap-3 text-primary">
            <Loader2 className="w-6 h-6 animate-spin" />
            <span className="text-sm font-mono uppercase tracking-widest text-muted-foreground">
              {job.status === "queued" ? "Queued…" : job.type === "speech" ? "Generating…" : "Transcribing…"}
            </span>
          </div>
        )}
      </div>
      <CardContent className="p-4 space-y-3">
        <div className="flex items-start justify-between gap-2">
          <p className="text-sm font-mono text-foreground font-semibold flex-1 line-clamp-2" title={title}>{title}</p>
          <Badge className={`uppercase text-[13px] tracking-wider shrink-0 border-transparent ${
            job.status === "completed"
              ? "bg-primary/15 text-primary"
              : job.status === "failed"
                ? "bg-destructive/15 text-destructive"
                : "bg-muted text-muted-foreground"
          }`}>
            {job.status}
          </Badge>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[13px] text-muted-foreground pt-2 border-t border-border/60">
          <span className="inline-flex items-center gap-1 bg-background px-2 py-0.5 rounded border border-border/60 font-mono uppercase">
            {job.type === "speech" ? <AudioLines className="w-3.5 h-3.5" /> : <FileText className="w-3.5 h-3.5" />}
            {job.type === "speech" ? "Speech" : "Transcript"}
          </span>
          {job.language && (
            <span className="bg-background px-2 py-0.5 rounded border border-border/60 font-mono uppercase">{job.language}</span>
          )}
          {duration && (
            <span className="bg-background px-2 py-0.5 rounded border border-border/60 font-mono">{duration}</span>
          )}
          <span className="ml-auto font-mono">
            {new Date(job.createdAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {job.status === "completed" && job.type === "speech" && (
            <Button size="sm" onClick={downloadAudio} disabled={downloading}
              className="font-mono font-bold tracking-wider text-[13px] bg-primary hover:bg-primary/90 text-primary-foreground">
              {downloading ? <Loader2 className="w-4 h-4 mr-1.5 animate-spin" /> : <Download className="w-4 h-4 mr-1.5" />}
              WAV
            </Button>
          )}
          {job.status === "completed" && job.type === "transcribe" && (
            <>
              <Button size="sm" onClick={() => onViewTranscript(job)}
                className="font-mono font-bold tracking-wider text-[13px] bg-primary hover:bg-primary/90 text-primary-foreground">
                <FileText className="w-4 h-4 mr-1.5" /> VIEW
              </Button>
              {job.transcript && <CopyButton text={job.transcript} />}
            </>
          )}
          <Button size="sm" variant="ghost" onClick={() => onDelete(job)} title="Delete job"
            className="ml-auto h-8 px-2 font-mono text-[13px] text-muted-foreground hover:text-destructive">
            <Trash2 className="w-4 h-4 mr-1" /> Delete
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

export default function Home() {
  const { toast } = useToast();
  const [mode, setMode] = useState<"clone" | "transcribe">("clone");
  const [referenceFile, setReferenceFile] = useState<File | null>(null);
  const [speechText, setSpeechText] = useState("");
  const [speechLanguage, setSpeechLanguage] = useState("en");
  const [consent, setConsent] = useState(false);
  const [transcribeFile, setTranscribeFile] = useState<File | null>(null);
  const [transcribeLanguage, setTranscribeLanguage] = useState("auto");
  const [timestamps, setTimestamps] = useState(true);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [loadingJobs, setLoadingJobs] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [selectedTranscriptId, setSelectedTranscriptId] = useState<string | null>(null);

  const refreshJobs = useCallback(async () => {
    try {
      const data = await listJobs();
      setJobs(data);
    } catch {
      // API may be offline in staging preview; keep the shell usable.
    } finally {
      setLoadingJobs(false);
    }
  }, []);

  useEffect(() => { refreshJobs(); }, [refreshJobs]);

  const hasActive = jobs.some((j) => j.status === "queued" || j.status === "running");
  useEffect(() => {
    if (!hasActive) return;
    const t = window.setInterval(refreshJobs, 2500);
    return () => window.clearInterval(t);
  }, [hasActive, refreshJobs]);

  const selectedTranscript = useMemo(() => {
    const done = jobs.filter((j) => j.type === "transcribe" && j.status === "completed" && j.transcript);
    return done.find((j) => j.id === selectedTranscriptId) || done[0] || null;
  }, [jobs, selectedTranscriptId]);

  const fail = (msg: string) => toast({ title: "Check that", description: msg, variant: "destructive" });

  const submitSpeech = async () => {
    if (!referenceFile) return fail("Add a reference voice sample first — upload or record 5–30 seconds.");
    if (!speechText.trim()) return fail("Type the text you want spoken.");
    if (speechText.trim().length > 500) return fail("Text is over the 500 character limit.");
    if (!consent) return fail("Confirm you have permission to clone this voice.");
    const form = new FormData();
    form.append("reference", referenceFile);
    form.append("text", speechText.trim());
    form.append("language", speechLanguage);
    form.append("consent", "true");
    setSubmitting(true);
    try {
      const job = await createSpeechJob(form);
      setJobs((prev) => [job, ...prev.filter((j) => j.id !== job.id)]);
      toast({ title: "Speech job queued", description: "It will appear in Recent Jobs when ready." });
      refreshJobs();
    } catch (e) {
      fail(e instanceof Error ? e.message : "Could not start the job.");
    } finally {
      setSubmitting(false);
    }
  };

  const submitTranscribe = async () => {
    if (!transcribeFile) return fail("Add an audio file first — upload or record.");
    if (transcribeFile.size > 25 * 1024 * 1024) return fail("File is over the 25MB limit.");
    const form = new FormData();
    form.append("file", transcribeFile);
    form.append("language", transcribeLanguage);
    form.append("timestamps", timestamps ? "true" : "false");
    setSubmitting(true);
    try {
      const job = await createTranscribeJob(form);
      setJobs((prev) => [job, ...prev.filter((j) => j.id !== job.id)]);
      setSelectedTranscriptId(job.id);
      toast({ title: "Transcription queued", description: "The transcript will appear below when ready." });
      refreshJobs();
    } catch (e) {
      fail(e instanceof Error ? e.message : "Could not start the job.");
    } finally {
      setSubmitting(false);
    }
  };

  const removeJob = async (job: Job) => {
    try {
      await deleteJob(job.id);
      setJobs((prev) => prev.filter((j) => j.id !== job.id));
      toast({ title: "Job deleted" });
    } catch (e) {
      fail(e instanceof Error ? e.message : "Delete failed.");
    }
  };

  const curlExample = mode === "clone"
    ? `curl -X POST "${API_BASE}/speech" \\\n  -H "X-VoxShot-Session: YOUR_SESSION" \\\n  -F "reference=@voice.wav" \\\n  -F "text=Hello from VoxShot" \\\n  -F "language=${speechLanguage}" -F "consent=true"`
    : `curl -X POST "${API_BASE}/transcribe" \\\n  -H "X-VoxShot-Session: YOUR_SESSION" \\\n  -F "file=@audio.mp3" \\\n  -F "language=${transcribeLanguage}" -F "timestamps=${timestamps}"`;
  const jsExample = mode === "clone"
    ? `const form = new FormData();\nform.append("reference", file);\nform.append("text", "Hello from VoxShot");\nform.append("consent", "true");\nawait fetch("${API_BASE}/speech", {\n  method: "POST", body: form,\n  headers: { "X-VoxShot-Session": session },\n});`
    : `const form = new FormData();\nform.append("file", file);\nform.append("language", "${transcribeLanguage}");\nawait fetch("${API_BASE}/transcribe", {\n  method: "POST", body: form,\n  headers: { "X-VoxShot-Session": session },\n});`;

  const selectClass = "w-full bg-background border border-border rounded-lg px-3 h-[52px] text-base font-mono text-foreground focus:outline-none focus:ring-2 focus:ring-primary/50";

  return (
    <div className="min-h-[100dvh] bg-background text-foreground">
      {/* Header */}
      <header className="border-b border-border bg-card/60 backdrop-blur-sm sticky top-0 z-10">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 md:px-8 py-3 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <div className="bg-primary/15 border border-primary/30 p-2 rounded-md shrink-0">
              <AudioLines className="w-4 h-4 text-primary" />
            </div>
            <div className="min-w-0">
              <h1 className="text-base sm:text-lg font-mono font-bold tracking-tight text-primary leading-none">VoxShot</h1>
              <p className="text-[13px] font-mono text-muted-foreground tracking-widest uppercase leading-none mt-1">by WOLVAREX</p>
            </div>
          </div>
          <div className="flex items-center gap-2 sm:gap-3 shrink-0 text-[13px] font-mono text-muted-foreground">
            <span className="hidden sm:inline">
              Creator: <span className="text-foreground/70">Silent Wolf</span>
            </span>
            <span className="hidden md:inline text-border">|</span>
            <Link href="/docs" className="flex items-center hover:text-primary transition-colors">
              <span className="hidden sm:inline">API Docs →</span>
              <span className="sm:hidden">Docs</span>
            </Link>
            <span className="hidden md:inline text-border">|</span>
            <a
              href="https://github.com/wolvarex-254"
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1.5 hover:text-primary transition-colors"
              aria-label="Open WOLVAREX on GitHub"
              title="Open Source on GitHub"
            >
              <Github className="w-4 h-4" />
              <span className="hidden sm:inline">Open Source</span>
            </a>
          </div>
        </div>
      </header>

      <div className="max-w-6xl mx-auto px-4 sm:px-6 md:px-8 py-6 sm:py-8 space-y-6">
        {/* Playground */}
        <section className="bg-card border border-border rounded-xl p-5 sm:p-6 shadow-xl space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
            <div>
              <p className="text-[13px] font-mono tracking-widest uppercase text-muted-foreground">Playground</p>
              <p className="text-sm font-mono text-muted-foreground/80 mt-1">
                {mode === "clone"
                  ? "Clone your voice — accent and all. Add a sample, type text, hear it spoken."
                  : "Add audio or video and get clean text back, with timestamps."}
              </p>
            </div>
            <div className="flex items-center gap-1 bg-background border border-border rounded-lg p-1 shrink-0 self-start">
              <button
                type="button"
                onClick={() => setMode("clone")}
                className={`flex items-center gap-1.5 px-3 py-2 rounded text-[13px] font-mono font-bold uppercase tracking-wider transition-all ${
                  mode === "clone" ? "bg-primary text-primary-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <AudioLines className="w-4 h-4" /> Clone Voice
              </button>
              <button
                type="button"
                onClick={() => setMode("transcribe")}
                className={`flex items-center gap-1.5 px-3 py-2 rounded text-[13px] font-mono font-bold uppercase tracking-wider transition-all ${
                  mode === "transcribe" ? "bg-primary text-primary-foreground shadow-sm" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <FileText className="w-4 h-4" /> Transcribe
              </button>
            </div>
          </div>

          {mode === "clone" ? (
            <div className="space-y-5">
              <AudioPicker
                key="clone-picker"
                id="reference"
                label="Reference voice · 5–30 seconds"
                hint="Drop a clean voice sample here, upload one, or record. Speak naturally — your accent is kept. One speaker, quiet room, no music."
                file={referenceFile}
                onFile={setReferenceFile}
                maxSeconds={30}
                recordLabel="RECORD SAMPLE"
                onError={fail}
              />
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <Label htmlFor="speech-text" className="text-[13px] uppercase tracking-widest font-mono text-muted-foreground">
                    Text to speak
                  </Label>
                  <span className={`text-[13px] font-mono ${speechText.length > 500 ? "text-destructive" : "text-muted-foreground"}`}>
                    {speechText.length}/500
                  </span>
                </div>
                <Textarea
                  id="speech-text"
                  value={speechText}
                  onChange={(e) => setSpeechText(e.target.value)}
                  placeholder="Type what the cloned voice should say…"
                  className="font-sans bg-background border-border focus-visible:ring-primary text-base min-h-[112px] leading-relaxed"
                />
              </div>
              <div className="flex flex-col md:flex-row gap-3 md:items-end">
                <div className="md:w-56 shrink-0">
                  <Label htmlFor="speech-language" className="text-[13px] uppercase tracking-widest font-mono text-muted-foreground mb-1.5 block">
                    Language
                  </Label>
                  <select
                    id="speech-language"
                    value={speechLanguage}
                    onChange={(e) => setSpeechLanguage(e.target.value)}
                    className={selectClass}
                  >
                    <option value="en">English</option>
                    <option value="sw" disabled>Swahili (coming soon)</option>
                  </select>
                </div>
                <label className="flex items-start gap-3 bg-background border border-border rounded-lg px-4 py-3.5 cursor-pointer flex-1">
                  <Checkbox
                    checked={consent}
                    onCheckedChange={(c) => setConsent(c === true)}
                    className="mt-0.5 shrink-0"
                  />
                  <span className="text-base leading-snug">
                    I have permission to clone this voice.
                    <span className="block text-sm text-muted-foreground mt-0.5">Only clone your own voice, or a voice you are allowed to use.</span>
                  </span>
                </label>
              </div>
              <div className="flex flex-col sm:flex-row gap-3">
                <Button
                  className="flex-1 sm:flex-none font-mono tracking-wider font-semibold text-sm sm:text-base py-5 px-8 bg-primary hover:bg-primary/90 text-primary-foreground shadow-lg shadow-primary/20"
                  onClick={submitSpeech}
                  disabled={submitting}
                >
                  {submitting ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <Play className="w-4 h-4 mr-2" />}
                  GENERATE SPEECH
                </Button>
                <p className="flex items-center gap-2 text-sm font-mono text-muted-foreground self-center">
                  <Clock3 className="w-4 h-4 shrink-0" />
                  Usually ready in seconds. Jobs run one at a time; samples and outputs auto-delete after 24 hours.
                </p>
              </div>
            </div>
          ) : (
            <div className="space-y-5">
              <AudioPicker
                key="transcribe-picker"
                id="transcribe-file"
                label="Audio or video · up to 25MB / 3 minutes"
                hint="Drop an audio or video file here, upload one, or record. MP3, WAV, M4A, OGG, WebM and MP4 work."
                file={transcribeFile}
                onFile={setTranscribeFile}
                maxSeconds={180}
                recordLabel="RECORD AUDIO"
                onError={fail}
              />
              <div className="flex flex-col sm:flex-row gap-3 sm:items-end">
                <div className="sm:w-56 shrink-0">
                  <Label htmlFor="transcribe-language" className="text-[13px] uppercase tracking-widest font-mono text-muted-foreground mb-1.5 block">
                    Language
                  </Label>
                  <select
                    id="transcribe-language"
                    value={transcribeLanguage}
                    onChange={(e) => setTranscribeLanguage(e.target.value)}
                    className={selectClass}
                  >
                    <option value="auto">Auto detect</option>
                    <option value="en">English</option>
                    <option value="sw">Swahili</option>
                  </select>
                </div>
                <div className="flex items-center gap-3 bg-background border border-border rounded-lg px-4 h-[52px]">
                  <Switch
                    id="timestamps"
                    checked={timestamps}
                    onCheckedChange={setTimestamps}
                    className="data-[state=checked]:bg-primary"
                  />
                  <Label htmlFor="timestamps" className="text-[13px] font-mono uppercase tracking-wider text-muted-foreground cursor-pointer whitespace-nowrap">
                    Timestamps
                  </Label>
                </div>
              </div>
              <div className="flex flex-col sm:flex-row gap-3">
                <Button
                  className="flex-1 sm:flex-none font-mono tracking-wider font-semibold text-sm sm:text-base py-5 px-8 bg-primary hover:bg-primary/90 text-primary-foreground shadow-lg shadow-primary/20"
                  onClick={submitTranscribe}
                  disabled={submitting}
                >
                  {submitting ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : <FileText className="w-4 h-4 mr-2" />}
                  TRANSCRIBE
                </Button>
                <p className="flex items-center gap-2 text-sm font-mono text-muted-foreground self-center">
                  <Clock3 className="w-4 h-4 shrink-0" />
                  Transcript, .txt and .srt downloads appear when the job completes.
                </p>
              </div>

              {selectedTranscript && (
                <div className="pt-5 border-t border-border animate-in fade-in slide-in-from-top-2 duration-200 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <h3 className="text-base font-mono font-bold tracking-tight">Transcript</h3>
                    <div className="flex flex-wrap items-center gap-2">
                      <CopyButton text={selectedTranscript.transcript || ""} label="Copy text" />
                      <Button size="sm" variant="secondary"
                        className="font-mono text-[13px] border border-border hover:border-primary/40 hover:text-primary"
                        onClick={() => downloadBlob(new Blob([selectedTranscript.transcript || ""], { type: "text/plain" }), `voxshot-${selectedTranscript.id}.txt`)}>
                        <Download className="w-4 h-4 mr-1.5" /> .TXT
                      </Button>
                      <Button size="sm" variant="secondary"
                        className="font-mono text-[13px] border border-border hover:border-primary/40 hover:text-primary"
                        disabled={!selectedTranscript.segments?.length}
                        onClick={() => downloadBlob(new Blob([toSrt(selectedTranscript.segments)], { type: "text/plain" }), `voxshot-${selectedTranscript.id}.srt`)}>
                        <Download className="w-4 h-4 mr-1.5" /> .SRT
                      </Button>
                    </div>
                  </div>
                  <div className="bg-background border border-border rounded-lg p-4 max-h-[320px] overflow-y-auto">
                    {selectedTranscript.segments?.length ? (
                      <div className="space-y-3">
                        {selectedTranscript.segments.map((seg, i) => (
                          <div key={i} className="flex gap-3">
                            <span className="text-[13px] font-mono text-primary shrink-0 pt-0.5">
                              {Math.floor(seg.start / 60)}:{String(Math.floor(seg.start % 60)).padStart(2, "0")}
                            </span>
                            <p className="text-base leading-relaxed">{seg.text}</p>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-base leading-relaxed whitespace-pre-wrap">{selectedTranscript.transcript}</p>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </section>

        {/* Recent Jobs */}
        <section className="space-y-4">
          <div className="flex items-center justify-between border-b border-border pb-3">
            <h2 className="text-base font-mono font-bold tracking-widest uppercase">Recent Jobs</h2>
            <Badge variant="outline" className="font-mono text-[13px] border-border text-muted-foreground">
              {jobs.length} ITEMS
            </Badge>
          </div>
          {loadingJobs && !jobs.length ? (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {[1, 2, 3].map((i) => (
                <div key={i} className="bg-card rounded-xl border border-border h-56 animate-pulse" />
              ))}
            </div>
          ) : !jobs.length ? (
            <div className="text-center py-16 bg-card border border-border rounded-xl px-4">
              <Layers className="w-10 h-10 text-muted-foreground/30 mx-auto mb-3" />
              <p className="text-muted-foreground font-mono text-sm">No jobs yet — run one above. Your jobs are private to this browser.</p>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
              {jobs.map((job) => (
                <JobCard
                  key={job.id}
                  job={job}
                  onDelete={removeJob}
                  onViewTranscript={(j) => { setMode("transcribe"); setSelectedTranscriptId(j.id); window.scrollTo({ top: 0, behavior: "smooth" }); }}
                />
              ))}
            </div>
          )}
        </section>

        {/* Integration Endpoint */}
        <section id="integration" className="bg-card border border-border rounded-xl overflow-hidden">
          <div className="px-5 sm:px-6 py-4 border-b border-border flex items-center gap-3">
            <div className="bg-primary/10 border border-primary/25 p-1.5 rounded">
              <Zap className="w-4 h-4 text-primary" />
            </div>
            <div>
              <h2 className="text-sm font-mono font-bold uppercase tracking-widest text-primary">Integration Endpoint</h2>
              <p className="text-[13px] font-mono text-muted-foreground mt-0.5">
                Live example — updates with the mode and settings above
              </p>
            </div>
          </div>
          <div className="p-5 sm:p-6 space-y-5">
            <div>
              <div className="flex items-center justify-between mb-2 gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-[13px] font-mono font-bold px-2 py-0.5 rounded bg-primary/15 text-primary border border-primary/20">POST</span>
                  <span className="text-[13px] font-mono text-muted-foreground">
                    {mode === "clone" ? "Returns a job — poll it, then download the audio" : "Returns a job — poll it for the transcript"}
                  </span>
                </div>
                <CopyButton text={`${API_BASE}${mode === "clone" ? "/speech" : "/transcribe"}`} />
              </div>
              <div className="bg-background border border-border rounded-lg p-4 font-mono text-sm break-all">
                <span className="text-muted-foreground">{API_BASE}</span>
                <span className="text-primary font-semibold">{mode === "clone" ? "/speech" : "/transcribe"}</span>
                <span className="text-foreground/50"> · multipart/form-data · header </span>
                <span className="text-primary/80">X-VoxShot-Session</span>
              </div>
              <p className="text-[13px] font-mono text-muted-foreground mt-2">
                Jobs are tied to your session header, so only you can list, download or delete them.
              </p>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              <div className="bg-background border border-border rounded-lg p-4">
                <div className="flex items-center justify-between mb-2">
                  <p className="text-[13px] font-mono text-muted-foreground uppercase tracking-widest">cURL</p>
                  <CopyButton text={curlExample} />
                </div>
                <pre className="text-[13px] font-mono text-foreground/75 overflow-x-auto leading-relaxed whitespace-pre">{curlExample}</pre>
              </div>
              <div className="bg-background border border-border rounded-lg p-4">
                <div className="flex items-center justify-between mb-2">
                  <p className="text-[13px] font-mono text-muted-foreground uppercase tracking-widest">JavaScript</p>
                  <CopyButton text={jsExample} />
                </div>
                <pre className="text-[13px] font-mono text-foreground/75 overflow-x-auto leading-relaxed whitespace-pre">{jsExample}</pre>
              </div>
            </div>

            <div className="pt-1">
              <div className="flex items-center gap-2 mb-3">
                <Code2 className="w-4 h-4 text-muted-foreground" />
                <span className="text-[13px] font-mono uppercase tracking-widest text-muted-foreground">All Endpoints</span>
              </div>
              <div className="bg-background border border-border rounded-lg px-3 sm:px-4">
                {ALL_ENDPOINTS.map((e) => (
                  <EndpointRefRow key={e.method + e.path} {...e} />
                ))}
              </div>
              <p className="text-[13px] font-mono text-muted-foreground mt-2">
                Base: <span className="text-primary/80">{API_BASE}</span>
                <span className="mx-2 text-border">·</span>
                Provider: <span className="text-foreground/60">WOLVAREX</span>
                <span className="mx-2 text-border">·</span>
                Creator: <span className="text-foreground/60">Silent Wolf</span>
              </p>
            </div>
          </div>
        </section>

        {/* Footer */}
        <footer className="border-t border-border pt-5 pb-8">
          <div className="flex flex-col sm:flex-row items-center justify-between gap-2 text-[13px] font-mono text-muted-foreground/70">
            <div className="flex items-center gap-4">
              <span>Provider: <span className="text-muted-foreground font-bold">WOLVAREX</span></span>
              <span>Creator: <span className="text-muted-foreground font-bold">Silent Wolf</span></span>
            </div>
            <span>API: <code className="text-primary/70">{API_BASE}</code></span>
          </div>
          <p className="text-center sm:text-left text-[13px] font-mono text-muted-foreground/50 mt-2">
            Voice cloning by{" "}
            <a href="https://huggingface.co/kyutai/pocket-tts" target="_blank" rel="noreferrer" className="text-primary/60 hover:text-primary">
              Pocket TTS
            </a>{" "}
            (Kyutai, CC-BY-4.0)
          </p>
        </footer>
      </div>
    </div>
  );
}
