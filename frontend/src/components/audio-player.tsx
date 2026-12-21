import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play, Volume2, VolumeX } from "lucide-react";

interface AudioPlayerProps {
  src: string;
  onDuration?: (seconds: number) => void;
  compact?: boolean;
}

function fmt(sec: number) {
  if (!Number.isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

const BAR_COUNT = 44;
// Deterministic fallback shape while the real waveform decodes (or if it can't).
const FALLBACK = Array.from({ length: BAR_COUNT }, (_, i) =>
  0.35 + 0.55 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.6)),
);

export default function AudioPlayer({ src, onDuration, compact = false }: AudioPlayerProps) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const barRef = useRef<HTMLDivElement>(null);
  const [playing, setPlaying] = useState(false);
  const [current, setCurrent] = useState(0);
  const [duration, setDuration] = useState(0);
  const [muted, setMuted] = useState(false);
  const [peaks, setPeaks] = useState<number[] | null>(null);

  useEffect(() => {
    setPlaying(false);
    setCurrent(0);
    setDuration(0);
    setPeaks(null);
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch(src);
        const buf = await res.arrayBuffer();
        const ctx = new (window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext)();
        const decoded = await ctx.decodeAudioData(buf);
        void ctx.close();
        if (cancelled) return;
        const data = decoded.getChannelData(0);
        const block = Math.floor(data.length / BAR_COUNT) || 1;
        const next: number[] = [];
        for (let i = 0; i < BAR_COUNT; i++) {
          let peak = 0;
          const start = i * block;
          for (let j = 0; j < block; j += Math.max(1, Math.floor(block / 64))) {
            peak = Math.max(peak, Math.abs(data[start + j] || 0));
          }
          next.push(Math.max(0.14, Math.min(1, Math.pow(peak, 0.55))));
        }
        setPeaks(next);
      } catch {
        // Keep the fallback shape; playback still works.
      }
    })();
    return () => { cancelled = true; };
  }, [src]);

  const bars = peaks ?? FALLBACK;
  const progress = duration > 0 ? current / duration : 0;

  const toggle = () => {
    const a = audioRef.current;
    if (!a) return;
    if (a.paused) void a.play();
    else a.pause();
  };

  const seekFromClientX = (clientX: number) => {
    const el = barRef.current;
    const a = audioRef.current;
    if (!el || !a || !duration) return;
    const rect = el.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    a.currentTime = ratio * duration;
    setCurrent(a.currentTime);
  };

  const timeLabel = useMemo(() => `${fmt(current)} / ${fmt(duration)}`, [current, duration]);

  return (
    <div
      className={`flex items-center gap-3 rounded-lg border border-primary/25 bg-primary/[0.06] ${
        compact ? "px-3 py-2.5" : "px-3.5 py-3"
      }`}
    >
      <audio
        ref={audioRef}
        src={src}
        preload="metadata"
        muted={muted}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => { setPlaying(false); setCurrent(0); }}
        onTimeUpdate={(e) => setCurrent(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => {
          const d = e.currentTarget.duration;
          if (Number.isFinite(d)) {
            setDuration(d);
            onDuration?.(d);
          }
        }}
        className="hidden"
      />
      <button
        type="button"
        onClick={toggle}
        aria-label={playing ? "Pause" : "Play"}
        className={`shrink-0 rounded-full bg-primary text-primary-foreground shadow-lg shadow-primary/25 transition-transform hover:scale-105 active:scale-95 ${
          compact ? "p-2.5" : "p-3"
        }`}
      >
        {playing ? <Pause className="w-4 h-4" fill="currentColor" /> : <Play className="w-4 h-4 ml-0.5" fill="currentColor" />}
      </button>

      <div className="flex-1 min-w-0 overflow-hidden">
        <div
          ref={barRef}
          role="slider"
          aria-label="Seek"
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(current)}
          tabIndex={0}
          onClick={(e) => seekFromClientX(e.clientX)}
          onKeyDown={(e) => {
            const a = audioRef.current;
            if (!a || !duration) return;
            if (e.key === "ArrowRight") a.currentTime = Math.min(duration, a.currentTime + 5);
            if (e.key === "ArrowLeft") a.currentTime = Math.max(0, a.currentTime - 5);
          }}
          className="flex items-center gap-[1px] h-9 w-full overflow-hidden cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-primary/50 rounded"
        >
          {bars.map((peak, i) => {
            const played = i / BAR_COUNT <= progress;
            return (
              <span
                key={i}
                className={`flex-1 min-w-[2px] rounded-full transition-colors duration-150 ${
                  played ? "bg-primary" : "bg-muted-foreground/35"
                } ${playing && played ? "opacity-100" : ""}`}
                style={{ height: `${Math.round(peak * 100)}%`, minHeight: 4 }}
              />
            );
          })}
        </div>
      </div>

      <span className="shrink-0 text-[13px] font-mono text-muted-foreground tabular-nums">{timeLabel}</span>
      <button
        type="button"
        onClick={() => setMuted((m) => !m)}
        aria-label={muted ? "Unmute" : "Mute"}
        className="shrink-0 text-muted-foreground hover:text-primary transition-colors"
      >
        {muted ? <VolumeX className="w-4.5 h-4.5" /> : <Volume2 className="w-4.5 h-4.5" />}
      </button>
    </div>
  );
}
