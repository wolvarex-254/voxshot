import { useState } from "react";
import { Link } from "wouter";
import {
  Copy, Check, ChevronRight, ArrowLeft, ExternalLink, Zap, Code2, BookOpen,
  AudioLines, ShieldCheck, Gauge,
} from "lucide-react";

const API_BASE = `${window.location.origin}/api`;

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={() => { navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1800); }}
      className={`inline-flex items-center gap-1.5 text-[13px] font-mono px-2.5 py-1.5 rounded border transition-all ${
        copied ? "border-primary/60 text-primary bg-primary/10" : "border-border text-muted-foreground hover:border-primary/40 hover:text-primary"
      }`}
    >
      {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
      {copied ? "Copied" : "Copy"}
    </button>
  );
}

function CodeBlock({ code, lang = "bash" }: { code: string; lang?: string }) {
  return (
    <div className="relative group">
      <div className="absolute top-2.5 right-2.5 sm:opacity-0 sm:group-hover:opacity-100 transition-opacity z-10">
        <CopyButton text={code} />
      </div>
      <pre className="bg-background border border-border rounded-lg p-4 pt-9 text-[13px] font-mono text-foreground/80 overflow-x-auto leading-relaxed whitespace-pre">
        <code>{code}</code>
      </pre>
      <span className="absolute top-2.5 left-3 text-[13px] font-mono text-muted-foreground/70 uppercase tracking-widest">{lang}</span>
    </div>
  );
}

function MethodBadge({ method }: { method: string }) {
  return (
    <span className={`text-[13px] font-mono font-bold px-2 py-0.5 rounded border shrink-0 ${
      method === "DELETE"
        ? "bg-destructive/10 text-destructive border-destructive/25"
        : method === "POST"
          ? "bg-primary/20 text-primary border-primary/30"
          : "bg-primary/10 text-primary border-primary/20"
    }`}>
      {method}
    </span>
  );
}

function ParamTable({ rows }: { rows: { name: string; type: string; required?: boolean; def?: string; desc: string }[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm font-mono border border-border rounded-lg overflow-hidden">
        <thead>
          <tr className="bg-muted/50 border-b border-border">
            {["Field", "Type", "Req", "Default", "Description"].map((h) => (
              <th key={h} className="text-left px-3 py-2 text-muted-foreground font-semibold tracking-wider text-[13px] uppercase">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name} className="border-b border-border/50 last:border-0 hover:bg-muted/20 transition-colors">
              <td className="px-3 py-2.5"><code className="text-primary">{r.name}</code></td>
              <td className="px-3 py-2.5 text-foreground/60">{r.type}</td>
              <td className="px-3 py-2.5">{r.required ? <span className="text-primary">Yes</span> : <span className="text-muted-foreground/60">No</span>}</td>
              <td className="px-3 py-2.5 text-muted-foreground">{r.def ?? "—"}</td>
              <td className="px-3 py-2.5 text-foreground/70 font-sans text-base">{r.desc}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const NAV = [
  { id: "overview", label: "Overview" },
  { id: "speech", label: "POST /speech" },
  { id: "transcribe", label: "POST /transcribe" },
  { id: "jobs", label: "GET /jobs" },
  { id: "job", label: "GET /jobs/:id" },
  { id: "file", label: "GET /jobs/:id/file" },
  { id: "delete", label: "DELETE /jobs/:id" },
  { id: "health", label: "GET /health" },
  { id: "limits", label: "Limits & privacy" },
  { id: "errors", label: "Errors" },
];

function Section({ id, method, path, title, children }: {
  id: string; method?: string; path?: string; title: string; children: React.ReactNode;
}) {
  return (
    <section id={id} className="scroll-mt-24 space-y-4">
      <div className="flex flex-wrap items-center gap-3 border-b border-border pb-3">
        {method && <MethodBadge method={method} />}
        {path && <code className="text-base font-mono text-primary font-semibold">{path}</code>}
        <h2 className="text-lg font-mono font-bold">{title}</h2>
      </div>
      {children}
    </section>
  );
}

const p = "text-base text-foreground/80 leading-relaxed";

export default function Docs() {
  const [active, setActive] = useState("overview");
  const scrollTo = (id: string) => {
    setActive(id);
    document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <div className="min-h-[100dvh] bg-background text-foreground">
      <header className="border-b border-border bg-card/60 backdrop-blur-sm sticky top-0 z-20">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 md:px-8 py-3 flex items-center justify-between gap-4">
          <div className="flex items-center gap-4 min-w-0">
            <Link href="/" className="inline-flex items-center gap-1.5 text-sm font-mono text-muted-foreground hover:text-primary transition-colors shrink-0">
              <ArrowLeft className="w-4 h-4" /> Back
            </Link>
            <div className="w-px h-5 bg-border hidden sm:block" />
            <div className="flex items-center gap-2 min-w-0">
              <BookOpen className="w-4 h-4 text-primary shrink-0" />
              <span className="text-base font-mono font-bold text-primary leading-none">VoxShot</span>
              <span className="text-sm font-mono text-muted-foreground hidden sm:inline">/ API Docs</span>
            </div>
          </div>
          <div className="flex items-center gap-3 text-[13px] font-mono text-muted-foreground shrink-0">
            <span className="hidden sm:inline">Provider: <span className="text-foreground/60">WOLVAREX</span></span>
            <span className="hidden md:inline text-border">|</span>
            <a href="https://github.com/wolvarex-254" target="_blank" rel="noopener noreferrer"
              className="flex items-center gap-1 hover:text-primary transition-colors">
              <ExternalLink className="w-3.5 h-3.5" /> GitHub
            </a>
          </div>
        </div>
      </header>

      <div className="max-w-7xl mx-auto px-4 sm:px-6 md:px-8 py-8 flex gap-8">
        <aside className="hidden lg:flex flex-col w-56 shrink-0">
          <nav className="sticky top-24 space-y-0.5">
            <p className="text-[13px] font-mono uppercase tracking-widest text-muted-foreground/70 px-3 py-2 mb-1">Endpoints</p>
            {NAV.map((n) => (
              <button
                key={n.id}
                type="button"
                onClick={() => scrollTo(n.id)}
                className={`w-full text-left text-sm font-mono px-3 py-2 rounded transition-colors ${
                  active === n.id ? "bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground hover:bg-muted/30"
                }`}
              >
                {n.label}
              </button>
            ))}
          </nav>
        </aside>

        <main className="flex-1 min-w-0 space-y-14">
          <div className="lg:hidden bg-card border border-border rounded-xl overflow-hidden">
            <div className="px-4 py-3 border-b border-border">
              <p className="text-[13px] font-mono uppercase tracking-widest text-muted-foreground">Endpoints</p>
            </div>
            <div className="divide-y divide-border/50">
              {NAV.map((n) => (
                <button
                  key={n.id}
                  type="button"
                  onClick={() => scrollTo(n.id)}
                  className="w-full flex items-center justify-between px-4 py-3 text-left text-sm font-mono text-foreground hover:bg-muted/20 transition-colors"
                >
                  {n.label}
                  <ChevronRight className="w-4 h-4 text-muted-foreground" />
                </button>
              ))}
            </div>
          </div>

          <section id="overview" className="scroll-mt-24">
            <div className="flex items-center gap-3 mb-6">
              <div className="bg-primary/10 border border-primary/25 p-2 rounded-lg">
                <AudioLines className="w-5 h-5 text-primary" />
              </div>
              <div>
                <h1 className="text-2xl font-mono font-bold">API Reference</h1>
                <p className="text-sm font-mono text-muted-foreground mt-0.5">VoxShot by WOLVAREX · Creator: Silent Wolf</p>
              </div>
            </div>
            <div className="space-y-4">
              <p className={p}>
                VoxShot clones a voice from a short sample — accent and all — and speaks your text in
                that voice, and it transcribes audio back to text with timestamps. Both run as jobs: you submit, poll the
                job until it completes, then download the audio or read the transcript.
              </p>
              <p className={p}>
                Every job belongs to a session. Send any stable random value in the{" "}
                <code className="text-primary font-mono text-sm bg-primary/10 px-1.5 py-0.5 rounded">X-VoxShot-Session</code>{" "}
                header and reuse it — only that session can list, download or delete its jobs. The
                website generates one per browser automatically.
              </p>
              <div className="bg-card border border-border rounded-xl p-5 space-y-3">
                <p className="text-[13px] font-mono uppercase tracking-widest text-muted-foreground">Base URL</p>
                <div className="flex flex-wrap items-center gap-3">
                  <code className="text-base font-mono text-primary break-all">{API_BASE}</code>
                  <CopyButton text={API_BASE} />
                </div>
                <p className="text-sm font-mono text-muted-foreground">
                  Uploads are multipart/form-data. Responses are JSON. Errors look like{" "}
                  <code className="text-primary">{"{ \"error\": \"...\" }"}</code>.
                </p>
              </div>
            </div>
          </section>

          <Section id="speech" method="POST" path="/speech" title="Clone a voice and speak text">
            <p className={p}>
              Upload a clean 5–30 second sample of one speaker plus the text to speak. Speak naturally
              in the sample: the clone keeps your accent and cadence, not a generic one. Jobs usually
              finish in seconds. Returns{" "}
              <code className="text-primary font-mono text-sm">202</code> with a job; poll{" "}
              <code className="text-primary font-mono text-sm">GET /jobs/:id</code> until{" "}
              <code className="text-primary font-mono text-sm">status</code> is{" "}
              <code className="text-primary font-mono text-sm">completed</code>, then download{" "}
              <code className="text-primary font-mono text-sm">/jobs/:id/file</code> (WAV).
              You must confirm consent — only clone voices you have permission to use.
            </p>
            <ParamTable rows={[
              { name: "reference", type: "file", required: true, desc: "Voice sample, 5–30s, up to 10MB. WAV/MP3/M4A/OGG/WebM." },
              { name: "text", type: "string", required: true, desc: "Text to speak, 1–500 characters." },
              { name: "language", type: "string", def: "en", desc: "en (English). Swahili speech is not available yet; Swahili transcription is." },
              { name: "consent", type: "boolean", required: true, desc: "Must be true: you have permission to clone this voice." },
            ]} />
            <CodeBlock code={`curl -X POST "${API_BASE}/speech" \\
  -H "X-VoxShot-Session: YOUR_SESSION" \\
  -F "reference=@voice.wav" \\
  -F "text=Hello from VoxShot" \\
  -F "language=en" -F "consent=true"`} />
            <CodeBlock lang="json" code={`{
  "id": "job_...",
  "type": "speech",
  "status": "queued",
  "language": "en",
  "textPreview": "Hello from VoxShot",
  "fileUrl": null,
  "error": null
}`} />
          </Section>

          <Section id="transcribe" method="POST" path="/transcribe" title="Transcribe audio to text">
            <p className={p}>
              Upload audio or video up to 25MB / 3 minutes. The completed job carries{" "}
              <code className="text-primary font-mono text-sm">transcript</code> plus timestamped{" "}
              <code className="text-primary font-mono text-sm">segments</code> you can turn into subtitles.
            </p>
            <ParamTable rows={[
              { name: "file", type: "file", required: true, desc: "Audio/video file, up to 25MB and 3 minutes." },
              { name: "language", type: "string", def: "auto", desc: "auto, en (English) or sw (Swahili)." },
              { name: "timestamps", type: "boolean", def: "true", desc: "Include segment timestamps." },
            ]} />
            <CodeBlock code={`curl -X POST "${API_BASE}/transcribe" \\
  -H "X-VoxShot-Session: YOUR_SESSION" \\
  -F "file=@audio.mp3" \\
  -F "language=auto" -F "timestamps=true"`} />
            <CodeBlock lang="json" code={`{
  "id": "job_...",
  "type": "transcribe",
  "status": "completed",
  "language": "en",
  "durationSeconds": 42.5,
  "transcript": "Hello from VoxShot.",
  "segments": [{ "start": 0.0, "end": 2.1, "text": "Hello from VoxShot." }],
  "error": null
}`} />
          </Section>

          <Section id="jobs" method="GET" path="/jobs" title="List your jobs">
            <p className={p}>Newest first, only jobs created with your session header.</p>
            <CodeBlock code={`curl "${API_BASE}/jobs" -H "X-VoxShot-Session: YOUR_SESSION"`} />
          </Section>

          <Section id="job" method="GET" path="/jobs/:id" title="Poll one job">
            <p className={p}>
              Status moves <code className="text-primary font-mono text-sm">queued → running → completed</code>{" "}
              or <code className="text-primary font-mono text-sm">failed</code> with an{" "}
              <code className="text-primary font-mono text-sm">error</code> message. Jobs run one at a time,
              so poll every few seconds.
            </p>
            <CodeBlock code={`curl "${API_BASE}/jobs/JOB_ID" -H "X-VoxShot-Session: YOUR_SESSION"`} />
          </Section>

          <Section id="file" method="GET" path="/jobs/:id/file" title="Download generated audio">
            <p className={p}>Returns the generated WAV for a completed speech job. Same session header required.</p>
            <CodeBlock code={`curl "${API_BASE}/jobs/JOB_ID/file" \\
  -H "X-VoxShot-Session: YOUR_SESSION" -o speech.wav`} />
          </Section>

          <Section id="delete" method="DELETE" path="/jobs/:id" title="Delete a job">
            <p className={p}>Deletes the job and its files immediately. Everything also auto-deletes after 24 hours.</p>
            <CodeBlock code={`curl -X DELETE "${API_BASE}/jobs/JOB_ID" -H "X-VoxShot-Session: YOUR_SESSION"`} />
          </Section>

          <Section id="health" method="GET" path="/health" title="Service health">
            <p className={p}>No session header needed. Reports service status, engines and queue depth.</p>
            <CodeBlock code={`curl "${API_BASE}/health"`} />
          </Section>

          <section id="limits" className="scroll-mt-24 space-y-4">
            <div className="flex items-center gap-3 border-b border-border pb-3">
              <Gauge className="w-5 h-5 text-primary" />
              <h2 className="text-lg font-mono font-bold">Limits &amp; privacy</h2>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="bg-card border border-border rounded-xl p-5 space-y-2">
                <p className="text-[13px] font-mono uppercase tracking-widest text-muted-foreground">Limits</p>
                <ul className="text-base text-foreground/80 leading-relaxed list-disc pl-5 space-y-1">
                  <li>Reference voice: 5–30 seconds, 10MB</li>
                  <li>Text: 500 characters per job</li>
                  <li>Transcription: 25MB, 3 minutes</li>
                  <li>One job runs at a time; per-IP rate limits apply</li>
                </ul>
              </div>
              <div className="bg-card border border-border rounded-xl p-5 space-y-2">
                <p className="text-[13px] font-mono uppercase tracking-widest text-muted-foreground flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-primary" /> Privacy
                </p>
                <ul className="text-base text-foreground/80 leading-relaxed list-disc pl-5 space-y-1">
                  <li>Jobs are private to your session — never listed publicly</li>
                  <li>Reference samples are deleted after generation</li>
                  <li>Uploads and outputs auto-delete after 24 hours</li>
                  <li>Voice cloning by Pocket TTS (Kyutai, CC-BY-4.0)</li>
                </ul>
              </div>
            </div>
          </section>

          <section id="errors" className="scroll-mt-24 space-y-4">
            <div className="flex items-center gap-3 border-b border-border pb-3">
              <Zap className="w-5 h-5 text-primary" />
              <h2 className="text-lg font-mono font-bold">Errors</h2>
            </div>
            <p className={p}>Errors return JSON with an <code className="text-primary font-mono text-sm">error</code> message.</p>
            <ParamTable rows={[
              { name: "400", type: "Bad request", desc: "Missing consent, text too long, unsupported language, or unreadable media." },
              { name: "404", type: "Not found", desc: "Job does not exist for your session." },
              { name: "413", type: "Too large", desc: "Upload over the size or duration cap." },
              { name: "429", type: "Rate limited", desc: "Too many jobs from your IP. Wait and retry." },
              { name: "500", type: "Server error", desc: "Generation or transcription failed; the job error says why." },
            ]} />
            <div className="flex items-center gap-2 text-sm font-mono text-muted-foreground">
              <Code2 className="w-4 h-4" />
              Base: <span className="text-primary/80">{API_BASE}</span>
              <span className="text-border">·</span> Provider: WOLVAREX
              <span className="text-border">·</span> Creator: Silent Wolf
            </div>
          </section>
        </main>
      </div>
    </div>
  );
}
