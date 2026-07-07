@echo off
rem Starts the API + dashboard server (via start_api.bat, in its own window)
rem if it isn't already answering on DASHBOARD_IP:DASHBOARD_PORT, then opens
rem the dashboard in the default browser.
setlocal
cd /d "%~dp0"

if exist .env (
    for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do set "%%A=%%B"
)

if not defined DASHBOARD_IP if defined API_HOST set "DASHBOARD_IP=%API_HOST%"
if not defined DASHBOARD_IP set "DASHBOARD_IP=0.0.0.0"
if not defined DASHBOARD_PORT if defined API_PORT set "DASHBOARD_PORT=%API_PORT%"
if not defined DASHBOARD_PORT set "DASHBOARD_PORT=8000"

set "BROWSE_HOST=%DASHBOARD_IP%"
if "%DASHBOARD_IP%"=="0.0.0.0" set "BROWSE_HOST=127.0.0.1"
set "URL=http://%BROWSE_HOST%:%DASHBOARD_PORT%/dashboard/"

call :probe
if not errorlevel 1 goto :open

echo Starting API server on %DASHBOARD_IP%:%DASHBOARD_PORT%
start "O365 Sign-In API" "%~dp0start_api.bat"
for /l %%I in (1,1,30) do (
    call :probe && goto :open
    timeout /t 1 /nobreak >nul
)
echo Server did not answer within 30 seconds; check the API window for errors.

:open
echo Dashboard: %URL%
start "" "%URL%"
exit /b 0

:probe
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 'http://%BROWSE_HOST%:%DASHBOARD_PORT%/health' | Out-Null; exit 0 } catch { exit 1 }" >nul 2>nul
exit /b %errorlevel%
