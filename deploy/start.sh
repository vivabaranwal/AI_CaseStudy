#!/bin/sh
# nginx in the background, the API as the main process: if the API stops, so
# does the container, and the host restarts it.
set -e
mkdir -p /tmp/nginx "$OUTPUTS_DIR"
# Render says which port to use; Hugging Face expects 7860.
sed "s/__PORT__/${PORT:-7860}/" /app/deploy/nginx.conf > /tmp/nginx/nginx.conf
nginx -c /tmp/nginx/nginx.conf
# One worker: job status and rate limits live in this process.
exec uvicorn backend.app:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log --no-proxy-headers --no-server-header
