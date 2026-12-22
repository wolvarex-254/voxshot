# VoxShot staging benchmark — 2026-12-21

VPS: 6 vCPU AMD EPYC @2.0GHz (AVX2, no AVX-512), 11GiB RAM, no GPU, Python 3.12.3.
All runs `nice -n 10`, one at a time, staging only (`<staging-dir>`).
Available RAM at start ~4.6GiB, varied 4.4–9.3GiB during the session (production load varies; swap in use).
Peak RAM = `/usr/bin/time -v` Maximum resident set size. RTF = compute seconds / audio seconds (lower better, >1 = slower than realtime).

## Install
- venv created with system python3-venv (already installed, no apt changes).
- torch 2.6.0+cpu + torchaudio 2.6.0+cpu: 33s. Deps (numpy 1.26.4, librosa 0.11.0, transformers 5.2.0, diffusers 0.29.0, conformer 0.3.2, s3tokenizer, spacy-pkuseg, pykakasi, pyloudnorm, omegaconf, safetensors, soundfile, faster-whisper 1.2.1): 59s. resemble-perth (git): 6s. chatterbox pinned ab55923c27757c90cfcc407baa57dc25a7d25217 `--no-deps`: 4s. Total install ~2min.
- venv size: 2.0G (1,981,817,507 bytes). pip_cache 522M (can be deleted before deploy).
- API note: Nano is NOT `chatterbox.tts_nano.ChatterboxNanoTTS` at this commit. It is
  `from chatterbox.tts_turbo import ChatterboxTurboTTS; ChatterboxTurboTTS.from_pretrained(device="cpu", nano=True)`
  (repo ResembleAI/chatterbox-nano). `generate(text, audio_prompt_path=...)`, sr=24000, reference must be >5s.
- faster-whisper 1.2.1 breaks with PyAV 19.1.0: `TypeError: open() got an unexpected keyword argument 'metadata_errors'`.
  Pinned `av==16.1.0` (binary wheel) fixes it. av==14.4.0 has no cp312 wheel (source build fails). Keep av==16.1.0 in requirements.
- Multilingual load downloads spacy-pkuseg model (34MB) to `~/.pkuseg/` on first use.

## Reference clip
Synthetic only, no real person cloned: ffmpeg flite voice `slt`,
`samples/reference_flite.wav`, 11.37s, 24kHz mono.
Text: "Hello this is a synthetic reference voice generated for testing. The quick brown fox jumps over the lazy dog near the river bank today. We are checking voice cloning on a server without a graphics card."

## Chatterbox Nano (English)
Sentence (25 words): "Welcome to VoxShot, the voice cloning and transcription service by Wolvarex, built for creators across Kenya and beyond, turning text into natural speech in seconds."
- Model download: 2.8G total (t3_nano_v1.safetensors 830M + s3gen.safetensors 1008M + s3gen_meanflow.safetensors 1016M + ve 5.5M + conds/tokenizer). Both s3gen variants are fetched.
- First load incl. download: 86.1s. Warm load (cached): 7.5s (import ~7–11s extra).
- Generation run 1: 39.3s for 11.20s audio, RTF 3.51, peak RSS 4,184,360 KB (~4.0GiB).
- Generation run 2 (warm): 42.1s for 10.56s audio, RTF 3.99, peak RSS 4,323,132 KB (~4.1GiB).
- Output `samples/nano_en.wav` 24kHz mono (ffprobe verified).
- Intelligibility (faster-whisper small, en): "Welcome to Vox Shot, the voice cloning and transcription service by Wolverex, built for creators across Kenya and beyond, turning text into natural speech in seconds." — only VoxShot/Wolvarex split/misheard. Cloning a flite voice still produced intelligible speech.

## faster-whisper int8 CPU
Models: small 464M (model.bin 462M), base 142M (model.bin 139M), in `hf_cache/whisper`.
- small: first load incl. download 16.4s; cached load 1.3–2.4s. Peak RSS ~1.47–1.56GB.
  - 11.20s clip: 7.45s, RTF 0.67, transcript above (near-perfect).
  - 60s looped clip (`samples/long60.wav`, nano sentence x5.4, no pauses): 220.5s RTF 3.67 (beam5, no VAD, 6 threads);
    189.5s RTF 3.16 (beam5, VAD, condition_on_previous_text=False, 4 threads);
    281.4s RTF 4.69 (beam1, VAD, 6 threads, under heavy production load — CPU contention, load avg ~8).
    Transcript content correct in all runs (5 full repeats + truncated 6th, as looped).
  - Note the jump from RTF 0.67 (11s) to >3 (60s continuous): long continuous speech with no pauses is the worst case here; short clips are fine. Only ~96–127% CPU was used despite cpu_threads=4–6, so threading is not scaling on this box.
- base: load incl. download 6.5s, peak RSS 529,336 KB (~0.5GiB).
  - 11.20s clip: 5.64s RTF 0.50, same near-perfect transcript.
  - 60s loop: 106.2s RTF 1.77, transcript mostly correct ("Vakshaat" x2, one duplicated "and").

## Chatterbox Multilingual V3 (Swahili)
`ChatterboxMultilingualTTS.from_pretrained(device="cpu", t3_model="v3")`, `generate(text, language_id="sw", audio_prompt_path=reference)`.
Sentence: "Habari yako, karibu sana kwenye VoxShot, huduma ya kubadilisha maandishi kuwa sauti kwa lugha ya Kiswahili."
- Model download: 3.0G (t3_mtl23ls_v3.safetensors 2.0G + s3gen.pt 1009M + ve.pt/conds/tokenizer ~8M).
- Load incl. download: 110.0s. Peak RSS 6,970,824 KB (~6.6GiB) — the heaviest thing tested; available RAM fell to ~4.4GiB during the run and production was not disturbed, but this is risky when production RAM is at its ~4.5GiB-available worst.
- Generation: 104.4s for 7.32s audio, RTF 14.26. Output `samples/mtl_sw.wav` 24kHz mono.
- Back-transcription (whisper small, language=sw, 9.6s): "Abariyako karibusa na kwenye voxhout, huduma yakubadili shaman di shiku wa sauti kwa luga yakis wahili." — phonetically recognisable Swahili, poor word segmentation (whisper-small Swahili limit). Auto-detect misread it as English (prob 0.254).
- Verdict: works, but RTF ~14 and ~6.6GiB peak make it queued/optional only on this VPS, never alongside Nano+Whisper, and ideally gated on free RAM. A 500-char Swahili job would take roughly 8–12 minutes.

## Disk kept in <staging-dir>
- venv 2.0G; hf_cache 6.4G total (Nano 2.8G + Multilingual V3 3.0G + whisper small 464M + base 142M, shared blob store);
  pip_cache 522M (deletable); samples 3.7M; logs/bench scripts small. Disk after: 78G free of 193G.

## Samples kept
- samples/reference_flite.wav (synthetic flite reference, 11.37s)
- samples/nano_en.wav (Nano English, 10.56s) + nano_en_first.wav (first run, 11.20s)
- samples/mtl_sw.wav (Multilingual V3 Swahili, 7.32s)
- samples/long60.wav (60s loop used for whisper)

## Failures encountered
1. `ModuleNotFoundError: No module named 'chatterbox.tts_nano'` — Nano lives in `chatterbox.tts_turbo` with `nano=True` (above).
2. faster-whisper + av 19.1.0 `metadata_errors` TypeError — fixed by pinning av==16.1.0.
3. One SSH session dropped during the beam1 whisper run ("Connection closed by remote host"); the job itself completed on the VPS and results were read from its log. No production impact observed.

## Extra runs + real API smoke (coordinator, same day)
- Nano warm rerun: import 12.9s, load 19.8s, generation 29.6s for 10.56s audio
  (RTF 2.81), peak RSS 4,261,740 KB. Generation varies 30–42s with VPS load.
- Whisper base (beam5, VAD, 4 threads): 83.5s for the 60s loop, RTF 1.39,
  peak RSS 583,128 KB, transcript near-perfect.
- Whisper tiny (beam5, VAD, 4 threads): 62.8s, RTF 1.05, peak RSS 398,836 KB,
  visibly worse transcript. Not recommended.
- Whisper small beam1 was slower than beam5 in both attempts; keep beam5.
- Real backend API smoke on staging (uvicorn 127.0.0.1:5013, nice, killed after):
  POST /api/speech with the synthetic reference completed in 35s wall including
  Nano load, output 4.36s 24kHz mono WAV (`samples/api_speech.wav`);
  POST /api/transcribe on that file completed in 25s wall including model swap
  to faster-whisper small, transcript "Hello from Voxshot, the speech was
  generated through the real API." with one 0.00–4.24s segment.
- pip_cache and tmp/data-smoke were deleted after benchmarking; venv (2.0G),
  hf_cache (7.0G incl. tiny + multilingual), backend copy, samples and logs kept.


## Pocket TTS (accent-preserving clone) — 2026-12-22, now the default engine

Why: Chatterbox Nano copies timbre but pronounces with its training accent —
a Kenyan-accented reference came out clean American, and Nano ignores
cfg_weight/exaggeration so tuning cannot fix it. Heavy multilingual models
(~6.6GiB, RTF ~14) were ruled out for this VPS.

Pocket TTS (Kyutai 100M, code MIT, weights CC-BY-4.0, cloning weights gated
on Hugging Face) measured on the same 6-core CPU VPS:

- Preset voice: ~4s generation for ~9s audio (RTF 0.46), peak RSS ~1.0GiB,
  load ~1.1s, weights 219MB. Pin `tokenizers<1`.
- Cloning (consented Kenyan-English reference, blind A/B vs Nano — Pocket
  picked as "sounds like me"): 2.1-2.9s per sentence, RTF 0.40-0.49,
  peak RSS ~1.66GiB, vs Nano 10.5-12.0s and ~4.12GiB on the same sentences.
- Full 482-char job through the real API: 22.9s wall -> 29.9s audio
  (Nano 500-char was ~2-3 minutes). Pocket + Whisper base resident together
  peak ~1.62GB total, so no model swapping.
- Output peaks hot (~-3dB); backend normalises to -1dBFS. Sentence-chunk
  long text (<=220 chars, 0.25s pauses).
- English only: Swahili speech returns 400, Swahili transcription works.
