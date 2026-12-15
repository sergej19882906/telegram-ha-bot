@echo off
REM Запуск бота в фоне с логированием в logs\bot.log
setlocal
cd /d "%~dp0.."
if not exist logs mkdir logs
if not exist .venv\Scripts\python.exe (
  echo Сначала выполните scripts\install.bat
  exit /b 1
)
start "ha-telegram-bot" /min .venv\Scripts\python.exe -m bot >> logs\bot.log 2>&1
echo Запущен. Логи: logs\bot.log
endlocal
