@echo off
setlocal EnableExtensions

cd /d "%~dp0.."

where docker >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Docker Desktop is not installed or not in PATH.
  exit /b 1
)
docker compose version >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Docker Compose v2 is unavailable. Start Docker Desktop first.
  exit /b 1
)

if not exist ".env" (
  if not exist ".env.example" (
    echo [ERROR] .env.example was not found.
    exit /b 1
  )
  copy /y ".env.example" ".env" >nul
  echo [INFO] Created .env from .env.example.
  echo [INFO] Change ADMIN_TOKEN and database secrets before sharing the service.
)

set "ACTION=%~1"
if "%ACTION%"=="" set "ACTION=up"
if /i "%ACTION%"=="up" goto up
if /i "%ACTION%"=="start" goto up
if /i "%ACTION%"=="stop" goto stop
if /i "%ACTION%"=="down" goto down
if /i "%ACTION%"=="restart" goto restart
if /i "%ACTION%"=="status" goto status
if /i "%ACTION%"=="logs" goto logs
echo Usage: %~nx0 [up^|start^|stop^|down^|restart^|status^|logs]
exit /b 2

:up
docker compose up -d --build
if errorlevel 1 exit /b 1
echo [OK] LuckyOps is running at http://localhost:8000 (change APP_PORT in .env if needed)
docker compose ps
exit /b 0

:stop
docker compose stop
exit /b %errorlevel%

:down
docker compose down
exit /b %errorlevel%

:restart
docker compose down
if errorlevel 1 exit /b 1
docker compose up -d --build
exit /b %errorlevel%

:status
docker compose ps
exit /b %errorlevel%

:logs
docker compose logs -f --tail=200
exit /b %errorlevel%
