@echo off
REM Удаление задачи автозапуска и виртуального окружения (файлы проекта не трогаем)
setlocal
cd /d "%~dp0.."
schtasks /Delete /TN "TelegramHABot" /F >nul 2>&1
if exist .venv rmdir /s /q .venv
echo Автозапуск и окружение удалены. Файлы (.env, state.json, логи) оставлены.
endlocal
