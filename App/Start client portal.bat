@echo off
title Fernhaven Wealth client portal
cd /d "%~dp0"
.venv\Scripts\python.exe start.py --open
if errorlevel 1 (
  echo.
  echo The client portal could not start. The text above says why.
  pause
)
