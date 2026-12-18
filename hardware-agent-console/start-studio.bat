@echo off
setlocal EnableExtensions EnableDelayedExpansion
title Hardware Agent Studio Launcher (PCB Studio)
cd /d "%~dp0"

if not defined HOST set "HOST=127.0.0.1"
if not defined PORT set "PORT=8010"
set "URL=http://%HOST%:%PORT%/studio"
set "HEALTH=http://%HOST%:%PORT%/api/studio/health"
set "PYTHON=%~dp0..\.venv\Scripts\python.exe"
set "BACKEND=%~dp0backend"
set "FRONTEND=%~dp0frontend"

echo [Studio] Project root: %CD%
echo [Studio] Target URL  : %URL%

if not exist "%PYTHON%" (
  echo [Studio] ERROR: Python venv not found at "%PYTHON%".
  echo [Studio] Create hardwareengineer\.venv and install backend\requirements.txt first.
  pause
  exit /b 1
)

if /i "%STUDIO_REBUILD%"=="1" goto build_frontend
if exist "%FRONTEND%\dist\index.html" goto frontend_ready

:build_frontend
echo [Studio] Building frontend bundle with npm...
pushd "%FRONTEND%"
call npm run build
if errorlevel 1 (
  echo [Studio] ERROR: frontend build failed.
  popd
  pause
  exit /b 1
)
popd

:frontend_ready
call :is_up
if not errorlevel 1 (
  echo [Studio] Server already running at %URL%
  goto open_browser
)

echo [Studio] Starting Studio backend (studio_server:app) on %HOST%:%PORT% ...
start "Hardware Agent Studio Server" /min /d "%BACKEND%" "%PYTHON%" -m uvicorn studio_server:app --host %HOST% --port %PORT%

set /a TRIES=0
:wait_loop
call :is_up
if not errorlevel 1 goto ready
set /a TRIES+=1
if !TRIES! GEQ 40 (
  echo [Studio] ERROR: backend did not become healthy within 40 seconds.
  echo [Studio] Inspect the minimized "Hardware Agent Studio Server" window for logs.
  pause
  exit /b 1
)
ping -n 2 127.0.0.1 >nul
goto wait_loop

:ready
echo [Studio] Backend is healthy: %HEALTH%
goto open_browser

:open_browser
if /i "%STUDIO_NO_BROWSER%"=="1" goto done
echo [Studio] Opening browser...
start "" "%URL%"
:done
echo [Studio] Studio ready: %URL%
echo [Studio] Keep the minimized server window open; close it to stop the backend.
exit /b 0

:is_up
curl -fsS -o nul "%HEALTH%" >nul 2>&1
exit /b %errorlevel%
