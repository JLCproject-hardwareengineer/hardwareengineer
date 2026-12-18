@echo off
setlocal EnableExtensions EnableDelayedExpansion
title JLC Hardware Agent Console Launcher
cd /d "%~dp0"

if not defined HOST set "HOST=127.0.0.1"
if not defined PORT set "PORT=8000"
set "URL=http://%HOST%:%PORT%/"
set "HEALTH=http://%HOST%:%PORT%/api/health"
set "PYTHON=%~dp0..\.venv\Scripts\python.exe"
set "BACKEND=%~dp0backend"
set "FRONTEND=%~dp0frontend"

echo [JLC Console] Project root: %CD%
echo [JLC Console] Target URL  : %URL%

if not exist "%PYTHON%" (
  echo [JLC Console] ERROR: Python venv not found at "%PYTHON%".
  echo [JLC Console] Create hardwareengineer\.venv and install backend\requirements.txt first.
  pause
  exit /b 1
)

if /i "%CONSOLE_REBUILD%"=="1" goto build_frontend
if exist "%FRONTEND%\dist\index.html" goto frontend_ready

:build_frontend
echo [JLC Console] Building frontend bundle with npm...
pushd "%FRONTEND%"
call npm run build
if errorlevel 1 (
  echo [JLC Console] ERROR: frontend build failed.
  popd
  pause
  exit /b 1
)
popd

:frontend_ready
call :is_up
if not errorlevel 1 (
  echo [JLC Console] Server already running at %URL%
  goto open_browser
)

echo [JLC Console] Starting FastAPI backend on %HOST%:%PORT% ...
start "JLC Hardware Agent Console Server" /min /d "%BACKEND%" "%PYTHON%" -m uvicorn app.main:app --host %HOST% --port %PORT%

set /a TRIES=0
:wait_loop
call :is_up
if not errorlevel 1 goto ready
set /a TRIES+=1
if !TRIES! GEQ 30 (
  echo [JLC Console] ERROR: backend did not become healthy within 30 seconds.
  echo [JLC Console] Inspect the minimized "JLC Hardware Agent Console Server" window for logs.
  pause
  exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto wait_loop

:ready
echo [JLC Console] Backend is healthy.
goto open_browser

:open_browser
if /i "%CONSOLE_NO_BROWSER%"=="1" goto done
echo [JLC Console] Opening browser...
start "" "%URL%"
:done
echo [JLC Console] Console ready: %URL%
echo [JLC Console] Keep the minimized server window open; close it to stop the backend.
exit /b 0

:is_up
curl -fsS -o nul "%HEALTH%" >nul 2>&1
exit /b %errorlevel%
