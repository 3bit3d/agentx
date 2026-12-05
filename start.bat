@echo off
rem AgentX - one-click start on Windows. First run installs everything, later runs just start.
setlocal
cd /d "%~dp0"
chcp 65001 >nul

if not exist ".venv\Scripts\python.exe" (
  echo [AgentX] Tao moi truong Python...
  python -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install -q --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -q -r backend\requirements.txt || goto :fail
)

if not exist "frontend\dist\index.html" (
  echo [AgentX] Build giao dien...
  pushd frontend
  call npm install --no-audit --no-fund || goto :fail
  call npm run build || goto :fail
  popd
)

if not exist "%USERPROFILE%\Desktop\AgentX.lnk" (
  echo [AgentX] Tao bieu tuong AgentX tren man hinh nen va Start menu...
  powershell -NoProfile -ExecutionPolicy Bypass -File tools\install_shortcuts.ps1 >nul
)

rem The server runs in the background (no console window) and keeps running after the window is closed.
rem Log: data\logs\server.log. Stop it: .venv\Scripts\pythonw.exe tools\agentx_launcher.py --stop
echo [AgentX] Dang mo AgentX...
start "" ".venv\Scripts\pythonw.exe" tools\agentx_launcher.py
goto :eof

:fail
echo [AgentX] Cai dat that bai. Can Python 3.11+ va Node.js 20+.
pause
