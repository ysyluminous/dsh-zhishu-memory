@echo off
rem Zhishu memory-service watchdog loop (41012/41016)
rem 2026-11-25: launched from Startup folder; calls watch-services.ps1 once per minute.
rem ASCII only on purpose - cmd.exe on a Chinese code page mangles UTF-8 batch files.
setlocal
set SCRIPT=D:\code\dsh-zhishu-memory\watchdog\watch-services.ps1
set LOG=D:\code\dsh-zhishu-memory\logs\watchdog-cmd.log
:loop
echo [%DATE% %TIME%] tick >> "%LOG%"
powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%SCRIPT%" -Once >> "%LOG%" 2>&1
timeout /t 60 /nobreak >nul
goto loop
