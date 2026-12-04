@echo off
rem Starts Doodlio on this computer and opens it in the browser.
rem  - With the Modal token file: the full app. The pose model (skeleton step) and the mesh
rem    builder run on Modal and wake up only when you reach those steps.
rem  - Without it: the interface only. Every page works; the skeleton step reports that the
rem    pose model is not available.
title Doodlio
cd /d "%~dp0"

set "PY="
py -3.11 -c "import sys" >nul 2>nul && set "PY=py -3.11"
if not defined PY py -3.12 -c "import sys" >nul 2>nul && set "PY=py -3.12"
if not defined PY (
  echo Python 3.11 or 3.12 is needed. Install it from python.org ^(tick "Add to PATH"^), then run this again.
  pause & exit /b 1
)

%PY% -c "import fastapi, uvicorn, httpx, cv2, numpy, scipy, skimage, PIL, yaml, multipart" >nul 2>nul
if errorlevel 1 (
  echo Installing the packages Doodlio needs ^(first run only^)...
  %PY% -m pip install -r requirements.txt
  if errorlevel 1 ( echo Package install failed. & pause & exit /b 1 )
)

set "TOKEN=%USERPROFILE%\.config\doodlio-modal.env"
echo.
if exist "%TOKEN%" (
  echo Doodlio is starting: full app, with the model on Modal.
) else (
  echo Doodlio is starting: INTERFACE ONLY.
  echo The skeleton and mesh steps need the Modal token file:
  echo   %TOKEN%
  echo Ask the team for it. Never commit it to GitHub.
)
echo The browser opens at http://127.0.0.1:8000  -  close this window to stop Doodlio.
echo.
start "" cmd /c "timeout /t 6 /nobreak >nul & start http://127.0.0.1:8000"

if exist "%TOKEN%" (
  %PY% deploy\modal\doodlio_local.py
) else (
  %PY% -m uvicorn doodlio.api:app --app-dir backend --host 127.0.0.1 --port 8000
)
pause
