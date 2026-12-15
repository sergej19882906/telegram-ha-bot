@echo off
REM Установка бота: виртуальное окружение, зависимости, .env и автозапуск в планировщике.
setlocal
cd /d "%~dp0.."

where python >nul 2>nul || (echo Python не найден в PATH & exit /b 1)

echo ==^> Создаю виртуальное окружение
python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt

if not exist .env (
  copy .env.example .env >nul
  echo ==^> Создан .env - заполните TELEGRAM_BOT_TOKEN, HA_TOKEN и ALLOWED_USER_IDS
) else (
  echo ==^> .env уже существует, не трогаю
)

if not exist logs mkdir logs

echo ==^> Настраиваю автозапуск (Планировщик задач, при входе в систему)
schtasks /Create /TN "TelegramHABot" /TR "%CD%\.venv\Scripts\python.exe -m bot" /SC ONLOGON /F >nul
echo ==^> Готово. Запуск: scripts\start.bat
endlocal
