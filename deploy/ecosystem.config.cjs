// VoxShot pm2 app — deployed 2026-12-21 on Briton's word:
// fast transcribe (Whisper base, 3-minute cap), free-with-caps, 24h retention.
// Backend runs from the venv/models prepared in /var/www/voxshot-staging.
module.exports = {
  apps: [
    {
      name: "voxshot-api",
      cwd: "/var/www/voxshot/backend",
      script: "/var/www/voxshot-staging/venv/bin/uvicorn",
      args: "app.main:app --host 127.0.0.1 --port 5012 --workers 1",
      interpreter: "none",
      env: {
        PYTHONUNBUFFERED: "1",
        HF_HOME: "/var/www/voxshot-staging/hf_cache",
        VOXSHOT_DATA_DIR: "/var/www/voxshot/data",
        VOXSHOT_TRUST_PROXY: "1",
        // Multilingual/Swahili speech stays OFF: generation did not finish
        // in the benchmark window on this VPS (see BENCHMARK.md). Do not
        // enable for public v1 without a queue/rate-limit rethink.
        VOXSHOT_TORCH_THREADS: "6",
        VOXSHOT_WHISPER_MODEL: "base",
        VOXSHOT_TRANSCRIBE_MAX_SECONDS: "180",
        VOXSHOT_RETENTION_HOURS: "24",
        VOXSHOT_WHISPER_CPU_THREADS: "4",
        OMP_NUM_THREADS: "6",
        MKL_NUM_THREADS: "6",
      },
      // Nano alone peaked at 4.26GB RSS in benchmarks; ceiling must clear it.
      max_memory_restart: "5500M",
      autorestart: true,
    },
  ],
};
