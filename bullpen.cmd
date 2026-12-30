@echo off
rem Usage: bullpen.cmd [port]. The default port is 8770.
setlocal
set "PORT=%~1"
if not defined PORT set "PORT=8770"
for /f "delims=0123456789" %%a in ("%PORT%") do (
  echo The port must be a number.
  pause
  exit /b 2
)
set "URL=http://127.0.0.1:%PORT%/"

"%SystemRoot%\System32\curl.exe" --silent --noproxy "*" --max-time 5 "%URL%" | "%SystemRoot%\System32\findstr.exe" /c:"<title>Bullpen</title>" >nul
if not errorlevel 1 (
  "%SystemRoot%\System32\curl.exe" --silent --show-error --fail --noproxy "*" --max-time 10 --output nul -H "Origin: http://127.0.0.1:%PORT%" -H "X-Bullpen: 1" -H "Content-Type: application/json" --data "{}" "%URL%api/open"
  if not errorlevel 1 (
    echo Bullpen is already running. It opened a new page.
    exit /b 0
  )
  echo Bullpen is already running, but it could not open the page that sends messages.
  echo Press Enter in its window, or close it and start it again. This opens the page to look at.
  start "" "%URL%"
  pause
  exit /b 1
)

where uv >nul 2>nul
if errorlevel 1 (
  echo uv was not found. Install it from https://docs.astral.sh/uv/ and try again.
  pause
  exit /b 1
)

title Bullpen
cd /d "%~dp0"
echo Close this window to stop Bullpen.
uv run bullpen --port %PORT%
if errorlevel 1 (
  echo.
  echo Bullpen stopped with an error. The message above says why.
  echo If it says the address is already in use, another program has port %PORT%. Try: bullpen.cmd 8771
  pause
  exit /b 1
)
