@echo off
rem docker-events-41012 launcher (user level, hidden window, no service, no admin).
rem Called by the Startup shortcut at logon; can also be double-clicked.
setlocal
set PS=pwsh.exe
where %PS% >nul 2>&1 || set PS=powershell.exe
start "" /min %PS% -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "D:\code\dsh-zhishu-memory\tools\docker-events-41012.ps1"
endlocal
