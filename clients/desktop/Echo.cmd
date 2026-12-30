@echo off
cd /d "%~dp0..\.."
python -m clients.desktop
if errorlevel 1 pause
