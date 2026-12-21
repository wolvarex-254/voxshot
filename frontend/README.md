# VoxShot frontend

React/Vite/Tailwind UI cloned from SnapShot's `screenshot-tool` (same shell,
colours and components), adapted for voice cloning + transcription.

## Run locally

```bash
npm install
PORT=5173 npm run dev        # proxies /api to http://127.0.0.1:5012
```

Override the API target with `VOXSHOT_API_TARGET=http://127.0.0.1:5012`.

## Build

```bash
npm run typecheck
npm run build                 # dist/public (VOXSHOT_OUT_DIR overrides)
```

Deploy shape (same as SnapShot): nginx serves `dist/public` statically and
proxies `/api/` to the FastAPI backend on 127.0.0.1:5012.

## Notes

- Jobs are tied to a per-browser session token (`localStorage` key
  `voxshot-session`, sent as `X-VoxShot-Session`). Audio downloads fetch a
  blob with that header, so job files are never public URLs.
- Recording uses `MediaRecorder` (WebM/Opus, MP4 on Safari) with a 30s cap
  for reference samples and 10min for transcription.
- OG image: `public/opengraph.png` (1200x630), regenerate with
  `python3 ../scripts/generate-og.py`.
