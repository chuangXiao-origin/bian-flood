@echo off
cd /d "%~dp0"
if exist ".runtime\public\" type nul > ".runtime\public\stop"
