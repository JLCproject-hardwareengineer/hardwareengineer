#!/usr/bin/env bash
# One-click launcher for the JLC Hardware Agent Console (Git Bash / macOS / Linux).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"
URL="http://${HOST}:${PORT}/"
HEALTH="http://${HOST}:${PORT}/api/health"
FRONTEND="${ROOT}/frontend"
BACKEND="${ROOT}/backend"

PYTHON="${ROOT}/../.venv/Scripts/python.exe"
if [ ! -x "${PYTHON}" ]; then
  PYTHON="${ROOT}/../.venv/bin/python"
fi

echo "[JLC Console] Project root: ${ROOT}"
echo "[JLC Console] Target URL  : ${URL}"

if [ ! -x "${PYTHON}" ]; then
  echo "[JLC Console] ERROR: Python venv not found under ${ROOT}/../.venv" >&2
  echo "[JLC Console] Create it and install backend/requirements.txt first." >&2
  exit 1
fi

if [ "${CONSOLE_REBUILD:-0}" = "1" ] || [ ! -f "${FRONTEND}/dist/index.html" ]; then
  echo "[JLC Console] Building frontend bundle with npm..."
  ( cd "${FRONTEND}" && npm run build )
fi

if curl -fsS -o /dev/null "${HEALTH}" >/dev/null 2>&1; then
  echo "[JLC Console] Server already running at ${URL}"
else
  echo "[JLC Console] Starting FastAPI backend on ${HOST}:${PORT} ..."
  (
    cd "${BACKEND}"
    nohup "${PYTHON}" -m uvicorn app.main:app --host "${HOST}" --port "${PORT}" \
      > "${BACKEND}/uvicorn-launcher.log" 2>&1 &
    echo $! > "${BACKEND}/uvicorn-launcher.pid"
  )
  healthy=0
  for _ in $(seq 1 30); do
    if curl -fsS -o /dev/null "${HEALTH}" >/dev/null 2>&1; then
      healthy=1
      break
    fi
    sleep 1
  done
  if [ "${healthy}" != "1" ]; then
    echo "[JLC Console] ERROR: backend did not become healthy. See backend/uvicorn-launcher.log" >&2
    exit 1
  fi
  echo "[JLC Console] Backend is healthy."
fi

if [ "${CONSOLE_NO_BROWSER:-0}" != "1" ]; then
  echo "[JLC Console] Opening browser..."
  if command -v cmd.exe >/dev/null 2>&1; then
    cmd.exe /c start "" "${URL}" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then
    open "${URL}" || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "${URL}" || true
  fi
fi

echo "[JLC Console] Console ready: ${URL}"
