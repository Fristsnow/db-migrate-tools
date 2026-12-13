@echo off
setlocal
cd /d "%~dp0"
uv run --locked migrate ui --port 0
if errorlevel 1 pause
