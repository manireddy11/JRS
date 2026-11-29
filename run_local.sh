#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

PY=python3
if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
fi

echo "Starting FastAPI backend on http://127.0.0.1:8000 ..."
"$PY" -m uvicorn api.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!
trap "kill $API_PID 2>/dev/null || true" EXIT

sleep 2
echo "Starting local Next.js UI on http://127.0.0.1:3000 ..."
cd frontend
if [ ! -d node_modules ]; then
  npm install
fi
npm run dev
