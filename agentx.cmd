@echo off
rem Ra lenh cho AgentX tu terminal: agentx ask "cau hoi", agentx task "viec", agentx tasks, agentx status
setlocal
set "PYTHONPATH=%~dp0backend"
"%~dp0.venv\Scripts\python.exe" -m agentx.cli %*
