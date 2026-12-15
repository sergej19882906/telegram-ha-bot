@echo off
REM Статус бота и свежесть heartbeat
setlocal
cd /d "%~dp0.."
tasklist /FI "IMAGENAME eq python.exe" /FO TABLE 2>nul | find "python.exe" >nul && (echo Процесс: запущен) || (echo Процесс: не запущен)
if exist .venv\Scripts\python.exe .venv\Scripts\python.exe healthcheck.py
endlocal
