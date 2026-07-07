@echo off
rem Windows equivalent of start_api.sh: loads .env, then runs uvicorn.
rem DASHBOARD_IP / DASHBOARD_PORT control where the API + dashboard listen;
rem legacy API_HOST / API_PORT still work as fallbacks.
setlocal
cd /d "%~dp0"

if exist .env (
    for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do set "%%A=%%B"
)

if not defined DASHBOARD_IP if defined API_HOST set "DASHBOARD_IP=%API_HOST%"
if not defined DASHBOARD_IP set "DASHBOARD_IP=0.0.0.0"
if not defined DASHBOARD_PORT if defined API_PORT set "DASHBOARD_PORT=%API_PORT%"
if not defined DASHBOARD_PORT set "DASHBOARD_PORT=8000"

where python >nul 2>nul
if errorlevel 1 (
    py -3 -m uvicorn api:app --host %DASHBOARD_IP% --port %DASHBOARD_PORT%
) else (
    python -m uvicorn api:app --host %DASHBOARD_IP% --port %DASHBOARD_PORT%
)
