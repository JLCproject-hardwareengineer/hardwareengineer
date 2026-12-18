#!/usr/bin/env bash
# One-click launcher for Hardware Agent Studio (PCB Studio, port 8010).
# Serves the built frontend at /studio and the Studio API at /api/studio/*.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8010}"
URL="http://${HOST}:${PORT}/studio"
HEALTH="http://${HOST}:${PORT}/api/studio/health"
FRONTEND="${ROOT}/frontend"
BACKEND="${ROOT}/backend"

PYTHON="${ROOT}/../.venv/Scripts/python.exe"
if [ ! -x "${PYTHON}" ]; then
  PYTHON="${ROOT}/../.venv/bin/python"
fi

echo "[Studio] Project root: ${ROOT}"
echo "[Studio] Target URL  : ${URL}"

if [ ! -x "${PYTHON}" ]; then
  echo "[Studio] ERROR: Python venv not found under ${ROOT}/../.venv" >&2
  echo "[Studio] Create it and install backend/requirements.txt first." >&2
  exit 1
fi

if [ "${STUDIO_REBUILD:-0}" = "1" ] || [ ! -f "${FRONTEND}/dist/index.html" ]; then
  echo "[Studio] Building frontend bundle with npm..."
  ( cd "${FRONTEND}" && npm run build )
fi

if curl -fsS -o /dev/null "${HEALTH}" >/dev/null 2>&1; then
  echo "[Studio] Server already running at ${URL}"
else
  echo "[Studio] Starting Studio backend (studio_server:app) on ${HOST}:${PORT} ..."
  (
    cd "${BACKEND}"
    nohup "${PYTHON}" -m uvicorn studio_server:app --host "${HOST}" --port "${PORT}" \
      > "${BACKEND}/uvicorn-studio.log" 2>&1 &
    echo $! > "${BACKEND}/uvicorn-studio.pid"
  )
  healthy=0
  for _ in $(seq 1 40); do
    if curl -fsS -o /dev/null "${HEALTH}" >/dev/null 2>&1; then
      healthy=1
      break
    fi
    sleep 1
  done
  if [ "${healthy}" != "1" ]; then
    echo "[Studio] ERROR: backend did not become healthy. See backend/uvicorn-studio.log" >&2
    exit 1
  fi
  echo "[Studio] Backend is healthy."
fi

if [ "${STUDIO_NO_BROWSER:-0}" != "1" ]; then
  echo "[Studio] Opening browser..."
  if command -v cmd.exe >/dev/null 2>&1; then
    cmd.exe /c start "" "${URL}" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then
    open "${URL}" || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "${URL}" || true
  fi
fi

echo "[Studio] Studio ready: ${URL}"
