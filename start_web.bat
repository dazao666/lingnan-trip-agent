@echo off
cd /d "%~dp0"
title Lingnan Trip Agent
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -u server.py --open %*
  goto :end
)
where python >nul 2>nul
if not errorlevel 1 (
  python -u server.py --open %*
  goto :end
)
echo Python 3.10+ was not found. Please install Python first.
pause
:end
