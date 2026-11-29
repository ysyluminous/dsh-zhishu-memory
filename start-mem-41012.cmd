@echo off
chcp 65001 >nul
setlocal
set REPO=D:\code\dsh-zhishu-memory
set PY=D:\Program Files\Python313\python.exe
set LOG=%REPO%\logs\service-41012.out.log
title 41012 zhishu-memory

rem idempotent: if health is ok, do nothing
powershell -NoProfile -Command "try{ $h=Invoke-RestMethod 'http://127.0.0.1:41012/health' -TimeoutSec 3; if($h.ok){ exit 0 } }catch{}; exit 1" >nul 2>&1
if %errorlevel%==0 (
  echo [OK] 41012 already running.
  goto :eof
)

echo [START] starting 41012 ...
cd /d "%REPO%"
start "" /b "%PY%" tools\run_41012.py >> "%LOG%" 2>&1

for /l %%i in (1,1,20) do (
  powershell -NoProfile -Command "try{ $h=Invoke-RestMethod 'http://127.0.0.1:41012/health' -TimeoutSec 2; if($h.ok){ exit 0 } }catch{}; exit 1" >nul 2>&1
  if not errorlevel 1 goto :up
  timeout /t 1 >nul
)
echo [FAIL] not up in 20s. log: %LOG%
goto :eof

:up
echo [OK] 41012 up: http://127.0.0.1:41012/health
echo     log: %LOG%
