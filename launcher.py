"""Точка входа для PyInstaller: python launcher.py или собранный бинарник.

Запускает того же бота, что и `python -m bot`; .env ищется в текущей папке.
"""

import asyncio

from bot.main import main

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
