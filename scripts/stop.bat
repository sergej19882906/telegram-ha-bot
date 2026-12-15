@echo off
REM Остановка бота и снятие задачи автозапуска
setlocal
cd /d "%~dp0.."
for /f "tokens=2" %%p in ('tasklist /FI "IMAGENAME eq python.exe" /FO LIST ^| find "PID:"') do set PID=%%p
schtasks /Delete /TN "TelegramHABot" /F >nul 2>&1
taskkill /IM python.exe /FI "WINDOWTITLE eq ha-telegram-bot*" /F >nul 2>&1
echo Остановка выполнена. Если бот остался: taskkill /IM python.exe /F
endlocal
