@echo off
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
where python >nul 2>&1
if errorlevel 1 (py -3 launch.py) else (python launch.py)
if errorlevel 1 pause
