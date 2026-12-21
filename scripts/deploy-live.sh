#!/usr/bin/env bash
set -euo pipefail

APP=/var/www/voxshot
echo "== VoxShot deploy $(date -Is) =="
test -d "$APP/frontend/dist/public"
test -f "$APP/frontend/dist/public/index.html"
test -f "$APP/frontend/dist/public/opengraph.png"
test -f "$APP/frontend/dist/public/favicon.svg"
test -x /var/www/voxshot-staging/venv/bin/python
test -d /var/www/voxshot-staging/hf_cache

mkdir -p "$APP/data"
chmod 755 "$APP" "$APP/frontend" "$APP/frontend/dist" "$APP/frontend/dist/public" "$APP/frontend/dist/public/assets"
chmod 700 "$APP/data"
find "$APP/frontend/dist/public" -type f -exec chmod 644 {} +
find "$APP/frontend/dist/public" -type d -exec chmod 755 {} +

# Confirm deployed config carries Briton's choices.
grep -q 'VOXSHOT_WHISPER_MODEL: "base"' "$APP/deploy/ecosystem.config.cjs"
grep -q 'VOXSHOT_TRANSCRIBE_MAX_SECONDS: "180"' "$APP/deploy/ecosystem.config.cjs"
grep -q 'whisper_model: str = "base"' "$APP/backend/app/config.py"
grep -q 'transcribe_max_seconds: float = 180.0' "$APP/backend/app/config.py"
if grep -Rqs "10 minutes" "$APP/frontend/dist/public/assets"; then
  echo "FAIL: stale 10-minute copy in bundle" >&2; exit 1
fi
grep -Rqs "3 minutes" "$APP/frontend/dist/public/assets"

# Start backend (replace only our own process if a previous attempt exists).
if pm2 describe voxshot-api >/dev/null 2>&1; then
  pm2 delete voxshot-api
fi
cd "$APP"
pm2 start deploy/ecosystem.config.cjs
pm2 save

# Wait for health.
ok=0
for i in $(seq 1 30); do
  if curl -sf http://127.0.0.1:5012/api/health; then echo; ok=1; break; fi
  sleep 2
done
if [ "$ok" != "1" ]; then
  echo "FAIL: backend health timeout" >&2
  pm2 logs voxshot-api --lines 80 --nostream || true
  exit 1
fi

# Install nginx vhost (wildcard cert), test, reload only.
cp "$APP/deploy/voxshot.xwolf.space.nginx.conf" /etc/nginx/sites-available/voxshot.xwolf.space
ln -sf /etc/nginx/sites-available/voxshot.xwolf.space /etc/nginx/sites-enabled/voxshot.xwolf.space
nginx -t
systemctl reload nginx

echo "== origin checks =="
curl -sk -o /dev/null -w "origin home %{http_code}\n" --resolve voxshot.xwolf.space:443:127.0.0.1 https://voxshot.xwolf.space/
curl -sk -o /dev/null -w "origin docs %{http_code}\n" --resolve voxshot.xwolf.space:443:127.0.0.1 https://voxshot.xwolf.space/docs
curl -sk --resolve voxshot.xwolf.space:443:127.0.0.1 https://voxshot.xwolf.space/api/health; echo
curl -sk -o /dev/null -w "snapshot %{http_code}\n" https://snapshot.xwolf.space/
pm2 describe voxshot-api | sed -n '1,30p'
echo "== deploy script done =="
