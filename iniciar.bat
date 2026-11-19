@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo No encuentro Python. Instalalo con este comando y vuelve a abrir este archivo:
  echo    winget install Python.Python.3.12
  pause
  exit /b
)
start "" http://localhost:8765
python servidor.py
pause
