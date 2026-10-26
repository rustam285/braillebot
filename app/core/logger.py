"""
core/logger.py

Централизованная система логирования для всего проекта.
Логи пишутся в консоль и в файл logs/braille_bot.log.

Использование:
    from core.logger import setup_logger
    logger = setup_logger(__name__)
    logger.info("Сообщение")
    logger.error("Ошибка", exc_info=True)
"""

import logging
import sys
from pathlib import Path
from typing import Optional

# Консоль Windows по умолчанию cp866/cp1251: эмодзи и прочие символы
# вне кодировки роняют StreamHandler с UnicodeEncodeError (дефект Д-9).
# Заменяем некодируемые символы, а не роняем логирование.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass


def setup_logger(
    name: str,
    level: int | None = None,      # None — берём LOG_LEVEL из .env
    log_file: Optional[str] = None
) -> logging.Logger:
    """
    Создает и настраивает logger с выводом в консоль и файл.

    Args:
        name: Имя логгера (обычно __name__ модуля)
        level: Уровень логирования (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Путь к файлу логов (по умолчанию logs/braille_bot.log)

    Returns:
        Настроенный logger
    """
    if level is None:
        # импорт строго внутри функции: config.py тянет только stdlib+dotenv
        # и ничего не импортирует из core — циклического импорта нет
        try:
            from config import get_log_level_int
            level = get_log_level_int()
        except Exception:
            level = logging.INFO
            logging.getLogger(__name__).warning(
                "LOG_LEVEL не разрешён, используется INFO", exc_info=True
            )
    logger = logging.getLogger(name)

    # Если у логгера уже есть обработчики, не добавляем новые
    if logger.handlers:
        return logger

    logger.setLevel(level)
    logger.propagate = False

    # Формат логов
    formatter = logging.Formatter(
        fmt='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    # Консольный вывод
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # Файловый вывод
    if log_file is None:
        if getattr(sys, "frozen", False):
            # PyInstaller onedir: __file__ указывает в _internal — логи
            # должны лежать рядом с exe
            log_dir = Path(sys.executable).parent / "logs"
        else:
            log_dir = Path(__file__).parent.parent / "logs"
        try:
            log_dir.mkdir(exist_ok=True)
        except OSError:
            # Program Files и т.п. — пишем в профиль пользователя
            log_dir = Path.home() / "BrailleBotLogs"
            log_dir.mkdir(exist_ok=True)
        log_file = str(log_dir / "braille_bot.log")

    try:
        file_handler = logging.FileHandler(
            log_file,
            encoding='utf-8',
            mode='a'
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except (OSError, PermissionError) as e:
        # Если не удалось создать файл логов, продолжаем только с консолью
        logger.warning(f"Не удалось создать файл логов {log_file}: {e}")

    return logger


def get_logger(name: str) -> logging.Logger:
    """
    Получить существующий logger или создать новый.
    Удобная обертка над setup_logger.
    """
    return setup_logger(name)
