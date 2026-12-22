// VoxShot pm2 app — Pocket TTS engine (deployed live 2026-12-22).
// Pocket needs numpy>=2, so it runs from pocket-venv; the old venv +
// Nano weights stay on disk for rollback.
module.exports = {
  apps: [
    {
      name: "voxshot-api",
      cwd: "/var/www/voxshot/backend",
      script: "/var/www/voxshot-staging/pocket-venv/bin/uvicorn",
      args: "app.main:app --host 127.0.0.1 --port 5012 --workers 1",
      interpreter: "none",
      env: {
        PYTHONUNBUFFERED: "1",
        // Pocket tokenizer cache; Whisper cache pointed separately.
        HF_HOME: "/var/www/voxshot-staging/pocket_hf_cache",
        HF_HUB_OFFLINE: "1",
        VOXSHOT_POCKET_WEIGHTS_PATH:
          "/var/www/voxshot-staging/pocket-weights/languages/english/model.safetensors",
        VOXSHOT_WHISPER_CACHE_DIR: "/var/www/voxshot-staging/hf_cache/faster-whisper",
        VOXSHOT_DATA_DIR: "/var/www/voxshot/data",
        VOXSHOT_TRUST_PROXY: "1",
        // Swahili speech OFF (no Swahili Pocket model); Swahili
        // transcription on. English cloning preserves accent.
        VOXSHOT_TORCH_THREADS: "6",
        VOXSHOT_WHISPER_MODEL: "base",
        VOXSHOT_TRANSCRIBE_MAX_SECONDS: "180",
        VOXSHOT_RETENTION_HOURS: "24",
        VOXSHOT_WHISPER_CPU_THREADS: "4",
        OMP_NUM_THREADS: "6",
        MKL_NUM_THREADS: "6",
      },
      // Pocket (~1.7GiB) + Whisper base (~0.6GiB) resident together;
      // ceiling clears both with headroom (was 5500M for Nano alone).
      max_memory_restart: "3500M",
      autorestart: true,
    },
  ],
};
