@echo off
title Finace Launcher
setlocal EnableExtensions

rem ---------------------------------------------------------------------------
rem  Finace launcher: starts the API (port 8000) and the website (port 5517),
rem  waits until both answer, then opens the sign-in page.
rem
rem  Where is the app? The first of these that contains backend\main.py:
rem    1. FINACE_HOME (set this environment variable to override)
rem    2. the folder this file is in            (file kept inside the project)
rem    3. a "Financial-AI" folder next to this file
rem    4. C:\projects\Financial-AI
rem ---------------------------------------------------------------------------

set "APP="
if defined FINACE_HOME if exist "%FINACE_HOME%\backend\main.py" set "APP=%FINACE_HOME%"
if not defined APP if exist "%~dp0backend\main.py" set "APP=%~dp0."
if not defined APP if exist "%~dp0Financial-AI\backend\main.py" set "APP=%~dp0Financial-AI"
if not defined APP if exist "C:\projects\Financial-AI\backend\main.py" set "APP=C:\projects\Financial-AI"
if defined APP for %%I in ("%APP%") do set "APP=%%~fI"

set "FRONTEND=%APP%\frontend"
set "PYTHON=%APP%\.venv\Scripts\python.exe"
set "URL=http://localhost:5517/auth.html"

echo.
echo ==========================================
echo       FINACE - SMART FINANCE ASSISTANT
echo ==========================================
echo.

if not defined APP (
    echo ERROR: Could not find the Finace project folder.
    echo Looked in: %%FINACE_HOME%%, %~dp0, %~dp0Financial-AI and C:\projects\Financial-AI
    echo Set FINACE_HOME to the project folder, or move this file into it.
    pause
    exit /b 1
)
echo Project: %APP%

if not exist "%FRONTEND%\auth.html" (
    echo ERROR: Login page not found.
    echo Expected: %FRONTEND%\auth.html
    pause
    exit /b 1
)

if not exist "%APP%\backend\.env" (
    echo ERROR: Backend configuration not found.
    echo Expected: %APP%\backend\.env
    echo Create it using backend\.env.example as a reference.
    pause
    exit /b 1
)

if not exist "%PYTHON%" (
    echo ERROR: Python environment not found.
    echo Expected: %PYTHON%
    echo.
    echo Create it with:  python -m venv .venv  then  .venv\Scripts\pip install -r backend\requirements.txt
    pause
    exit /b 1
)

rem Already running? Then just open the browser.
powershell -NoProfile -Command "try { $a = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 3; $b = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5517/auth.html' -TimeoutSec 3; if ($a.StatusCode -eq 200 -and $b.StatusCode -eq 200) { exit 0 } } catch {}; exit 1"
if not errorlevel 1 (
    echo Finace is already running. Opening it...
    start "" "%URL%"
    exit /b 0
)

echo Checking backend configuration...
pushd "%APP%"
"%PYTHON%" -c "import os; from dotenv import dotenv_values; values = dotenv_values(r'backend\.env'); required = ('FIN_AI_DB_HOST', 'FIN_AI_DB_USER', 'FIN_AI_DB_PASSWORD', 'FIN_AI_DB_NAME', 'FIN_AI_JWT_SECRET_KEY', 'FIN_AI_OPENROUTER_API_KEY'); effective = lambda name: os.environ.get(name, '').strip() or values.get(name, '') or ''; missing = [name for name in required if not effective(name).strip()]; print('Missing required settings: ' + ', '.join(missing) if missing else 'Required backend settings are present.'); mail = ('FIN_AI_MAIL_USERNAME', 'FIN_AI_MAIL_PASSWORD', 'FIN_AI_MAIL_FROM'); mail_missing = [name for name in mail if not effective(name).strip()]; print('WARNING: Email OTP is unavailable; configure: ' + ', '.join(mail_missing) if mail_missing else 'Email settings are present.'); raise SystemExit(bool(missing))"
set "CONFIG_RESULT=%ERRORLEVEL%"
popd
if not "%CONFIG_RESULT%"=="0" (
    echo ERROR: Add the missing setting names to backend\.env before launching.
    pause
    exit /b 1
)

echo Checking required local ports...
powershell -NoProfile -Command "$busy = foreach ($port in 8000, 5517) { $c = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1; if ($c) { $p = Get-Process -Id $c.OwningProcess -ErrorAction SilentlyContinue; '{0} (used by {1}, PID {2})' -f $port, $p.ProcessName, $c.OwningProcess } }; if ($busy) { Write-Output ('Ports already in use: ' + ($busy -join '; ')); exit 1 }; exit 0"
if errorlevel 1 (
    echo ERROR: Another program is using the port above. Close it ^(or end that PID in Task Manager^) and run this again.
    pause
    exit /b 1
)

echo Starting FastAPI backend...
start "Finace Backend" powershell -NoExit -Command "Set-Location -LiteralPath '%APP%'; Get-ChildItem Env:FIN_AI_* | Where-Object { [string]::IsNullOrWhiteSpace($_.Value) } | ForEach-Object { Remove-Item ('Env:' + $_.Name) }; $env:FIN_AI_JOBS = 'separate'; & '%PYTHON%' -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"

echo Starting e-mails and alerts...
start "Finace Alerts" /min powershell -NoExit -Command "Set-Location -LiteralPath '%APP%'; & '%PYTHON%' -m backend.jobs"

echo Starting frontend server...
start "Finace Frontend" powershell -NoExit -Command "Set-Location -LiteralPath '%APP%'; & '%PYTHON%' scripts\serve_frontend.py 5517"

echo Waiting for the backend to become ready (the AI model takes a minute or two to load)...
powershell -NoProfile -Command "$deadline = (Get-Date).AddSeconds(240); do { try { $response = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 2; if ($response.StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Seconds 2 } while ((Get-Date) -lt $deadline); exit 1"
if errorlevel 1 (
    echo ERROR: Backend did not become ready. Check the "Finace Backend" window for the error.
    pause
    exit /b 1
)

echo Waiting for the website...
powershell -NoProfile -Command "$deadline = (Get-Date).AddSeconds(30); do { try { $response = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5517/auth.html' -TimeoutSec 2; if ($response.StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Seconds 1 } while ((Get-Date) -lt $deadline); exit 1"
if errorlevel 1 (
    echo ERROR: Website did not start. Check the "Finace Frontend" window for the error.
    pause
    exit /b 1
)

echo Opening Finace...
start "" "%URL%"

echo.
echo Finace is running. Keep its windows open while you use it ^(Backend, Frontend, Alerts^).
echo Close them ^(or press Ctrl+C in each^) to stop Finace.
echo.
timeout /t 8 >nul
exit /b 0
