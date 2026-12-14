@echo off
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
where python >nul 2>&1
if errorlevel 1 (py -3 public_demo.py) else (python public_demo.py)
if errorlevel 1 pause
