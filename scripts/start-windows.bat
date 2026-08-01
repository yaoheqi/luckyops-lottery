@echo off
setlocal EnableExtensions

cd /d "%~dp0.."
set "VENV=%CD%\.venv"
set "PYTHON=%VENV%\Scripts\python.exe"
set "PID_FILE=%CD%\.runtime\app.pid"
set "LOG_FILE=%CD%\.runtime\app.log"
set "ERROR_LOG_FILE=%CD%\.runtime\app.error.log"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python 3.12+ is required and must be in PATH.
  exit /b 1
)

if not exist "%PYTHON%" (
  echo [INFO] Creating Python virtual environment...
  python -m venv "%VENV%"
  if errorlevel 1 exit /b 1
)

if not exist "%VENV%\.deps-installed" (
  echo [INFO] Installing Python dependencies...
  "%PYTHON%" -m pip install --upgrade pip
  if errorlevel 1 exit /b 1
  "%PYTHON%" -m pip install -r requirements.txt
  if errorlevel 1 exit /b 1
  type nul > "%VENV%\.deps-installed"
)

if not exist ".env" (
  copy /y ".env.example" ".env" >nul
  echo [INFO] Created .env from .env.example.
)
findstr /b /c:"DATABASE_URL=" ".env" >nul 2>nul
if errorlevel 1 echo DATABASE_URL=postgresql+psycopg://lottery:lottery@localhost:5432/lottery>>".env"

if not exist ".runtime" mkdir ".runtime"

set "ACTION=%~1"
if "%ACTION%"=="" set "ACTION=up"
if /i "%ACTION%"=="up" goto up
if /i "%ACTION%"=="start" goto up
if /i "%ACTION%"=="stop" goto stop
if /i "%ACTION%"=="restart" goto restart
if /i "%ACTION%"=="status" goto status
if /i "%ACTION%"=="logs" goto logs
echo Usage: %~nx0 [up^|start^|stop^|restart^|status^|logs]
exit /b 2

:up
if exist "%PID_FILE%" goto status
echo [INFO] Starting FastAPI at http://localhost:8000 ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=Start-Process -FilePath '%PYTHON%' -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000' -WorkingDirectory '%CD%' -RedirectStandardOutput '%LOG_FILE%' -RedirectStandardError '%ERROR_LOG_FILE%' -PassThru; Set-Content -Path '%PID_FILE%' -Value $p.Id"
if errorlevel 1 exit /b 1
echo [OK] LuckyOps started. Logs: %LOG_FILE%
exit /b 0

:stop
if not exist "%PID_FILE%" (
  echo [INFO] LuckyOps is not running.
  exit /b 0
)
set /p PID=<"%PID_FILE%"
taskkill /PID %PID% /T /F >nul 2>nul
del /q "%PID_FILE%" >nul 2>nul
echo [OK] LuckyOps stopped.
exit /b 0

:restart
call "%~f0" stop
call "%~f0" up
exit /b %errorlevel%

:status
if not exist "%PID_FILE%" (
  echo [INFO] LuckyOps is not running.
  exit /b 0
)
set /p PID=<"%PID_FILE%"
tasklist /FI "PID eq %PID%" | findstr /c:"%PID%" >nul
if errorlevel 1 (
  echo [WARN] Stale PID file found; cleaning it up.
  del /q "%PID_FILE%" >nul 2>nul
  exit /b 1
)
echo [OK] LuckyOps is running with PID %PID% at http://localhost:8000
exit /b 0

:logs
if not exist "%LOG_FILE%" (
  echo [INFO] No log file yet.
  exit /b 0
)
powershell -NoProfile -Command "Get-Content -Path '%LOG_FILE%','%ERROR_LOG_FILE%' -Wait"
exit /b %errorlevel%
