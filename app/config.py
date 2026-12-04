"""
config.py

Централизованная конфигурация приложения Braille Bot.
Все настройки в одном месте для удобного управления.

Использование:
    from config import config
    window.resize(int(screen_w * config.WINDOW_WIDTH_RATIO), ...)
"""

import os
from dataclasses import dataclass
from typing import Tuple
from dotenv import load_dotenv

load_dotenv()


def _env_int(name: str, default: int) -> int:
    """os.getenv даёт "" для определённой, но пустой переменной — не валимся."""
    raw = (os.getenv(name) or "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = (os.getenv(name) or "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


@dataclass
class AppConfig:
    """Основные настройки приложения"""

    # ═══════════════════════════════════════════════════════════
    # GUI (PySide6 + Material)
    # ═══════════════════════════════════════════════════════════
    # Тема оформления: high_contrast (по умолчанию — чёрный фон, белый
    # текст, жёлтый акцент, максимально контрастная для слабовидящих)
    # | light_blue | dark_teal | system (без qt-material, системная Qt —
    # запасной вариант для очень слабых ПК)
    THEME: str = os.getenv("THEME", "high_contrast")
    # Множитель размера шрифта для слабовидящих (1.0 — стандарт)
    FONT_SCALE: float = _env_float("FONT_SCALE", 1.0)

    # ═══════════════════════════════════════════════════════════
    # Окно приложения
    # ═══════════════════════════════════════════════════════════
    WINDOW_WIDTH_RATIO: float = 0.75      # 75% от ширины экрана
    WINDOW_HEIGHT_RATIO: float = 0.8      # 80% от высоты экрана

    # ═══════════════════════════════════════════════════════════
    # Цвета (RGB)
    # ═══════════════════════════════════════════════════════════
    COLOR_GRAY: Tuple[int, int, int] = (200, 200, 200)
    COLOR_BLUE: Tuple[int, int, int] = (0, 70, 225)
    COLOR_BLACK: Tuple[int, int, int] = (0, 0, 0)
    COLOR_WHITE: Tuple[int, int, int] = (255, 255, 255)

    COLOR_MENU_BLUE: Tuple[int, int, int] = (100, 149, 237)
    COLOR_MENU_BLUE_DARK: Tuple[int, int, int] = (70, 120, 200)
    COLOR_MENU_GREEN: Tuple[int, int, int] = (60, 160, 80)
    COLOR_MENU_GREEN_DARK: Tuple[int, int, int] = (40, 120, 60)

    # ═══════════════════════════════════════════════════════════
    # Шрифты
    # ═══════════════════════════════════════════════════════════
    FONT_NAME: str = "arial"
    FONT_SIZE_LARGE: int = 32
    FONT_SIZE_MEDIUM: int = 24
    FONT_SIZE_SMALL: int = 20
    FONT_SIZE_TINY: int = 16

    # ═══════════════════════════════════════════════════════════
    # Брайль - визуализация точек
    # ═══════════════════════════════════════════════════════════
    BRAILLE_CIRCLE_RADIUS_RATIO: float = 0.05

    BRAILLE_DOT_POSITIONS: Tuple[Tuple[float, float], ...] = (
        (0.09, 0.15),  # Точка 1
        (0.09, 0.50),  # Точка 2
        (0.09, 0.85),  # Точка 3
        (0.27, 0.15),  # Точка 4
        (0.27, 0.50),  # Точка 5
        (0.27, 0.85),  # Точка 6
    )

    # ═══════════════════════════════════════════════════════════
    # Arduino
    # ═══════════════════════════════════════════════════════════
    ARDUINO_BAUD_RATE: int = _env_int("ARDUINO_BAUD_RATE", 9600)
    ARDUINO_TIMEOUT: float = 0.1
    ARDUINO_DEFAULT_PORT: str = os.getenv("ARDUINO_PORT", "COM3")

    # ═══════════════════════════════════════════════════════════
    # База данных
    # ═══════════════════════════════════════════════════════════
    DATABASE_URL: str = os.getenv("DATABASE_URL", "")
    # Для одной школы (десятки учеников) достаточно 2/5 соединений:
    # пулеры (Supabase) считают каждый коннект, 20 на клиент — расточительно
    DB_POOL_MIN_CONN: int = _env_int("DB_POOL_MIN_CONN", 2)
    DB_POOL_MAX_CONN: int = _env_int("DB_POOL_MAX_CONN", 5)
    DB_CONNECT_TIMEOUT: int = 5  # Уменьшено для более быстрого таймаута

    # ═══════════════════════════════════════════════════════════
    # Логирование
    # ═══════════════════════════════════════════════════════════
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")
    LOG_DIR: str = "logs"
    LOG_FILE: str = "braille_bot.log"

    # ═══════════════════════════════════════════════════════════
    # TTS (Text-to-Speech)
    # ═══════════════════════════════════════════════════════════
    TTS_RATE: int = 150           # Скорость речи
    TTS_VOICE: str = "russian"    # Язык

    # ═══════════════════════════════════════════════════════════
    # Задержки (миллисекунды)
    # ═══════════════════════════════════════════════════════════
    DELAY_AFTER_SOUND: int = 2500      # Задержка после звука
    DELAY_BEFORE_WORD: int = 2500      # Задержка перед словом
    DELAY_INITIAL_DICTATION: int = 5500  # Задержка в начале диктанта
    DELAY_LETTER_ANNOUNCEMENT: int = 4500  # Задержка объявления буквы
    # Этап 2: «неправильно» (1,09 с) → «Правильно: слово»; звук
    # результата слова → «Ваша оценка N»
    DELAY_REVEAL_WORD: int = 1200
    # Этап 2: «диктант завершён» (1,57 с) → «Ваша оценка N» (при «стоп»)
    DELAY_GRADE_ANNOUNCE: int = 1800

    # ═══════════════════════════════════════════════════════════
    # Главное меню
    # ═══════════════════════════════════════════════════════════
    MENU_BUTTON_WIDTH: int = 370
    MENU_BUTTON_HEIGHT: int = 52
    MENU_START_Y: int = 60
    MENU_SPACING: int = 72
    MENU_BORDER_RADIUS: int = 12

    # ═══════════════════════════════════════════════════════════
    # Пути к ресурсам
    # ═══════════════════════════════════════════════════════════
    IMAGES_DIR: str = "images"
    SOUNDS_DIR: str = "sounds"

    # ═══════════════════════════════════════════════════════════
    # Разработка
    # ═══════════════════════════════════════════════════════════
    DEBUG: bool = os.getenv("DEBUG", "False").lower() == "true"


# Глобальный экземпляр конфигурации
config = AppConfig()


def get_log_level_int() -> int:
    """
    Преобразует строковый уровень логирования в int для logging.

    Returns:
        int: Уровень логирования (logging.DEBUG, logging.INFO, и т.д.)
    """
    import logging
    levels = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARNING": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
    }
    return levels.get(config.LOG_LEVEL.upper(), logging.INFO)


def validate_config() -> bool:
    """
    Проверяет корректность конфигурации.

    Returns:
        bool: True если конфигурация валидна

    Raises:
        ValueError: Если конфигурация некорректна
    """
    errors = []

    # Проверка DATABASE_URL
    if not config.DATABASE_URL:
        errors.append("DATABASE_URL не задан в .env файле")

    # Проверка пула соединений
    if config.DB_POOL_MIN_CONN < 1:
        errors.append(f"DB_POOL_MIN_CONN должен быть >= 1, получено: {config.DB_POOL_MIN_CONN}")

    if config.DB_POOL_MAX_CONN < config.DB_POOL_MIN_CONN:
        errors.append(f"DB_POOL_MAX_CONN ({config.DB_POOL_MAX_CONN}) должен быть >= DB_POOL_MIN_CONN ({config.DB_POOL_MIN_CONN})")

    if errors:
        raise ValueError("Ошибки конфигурации:\n" + "\n".join(f"  - {e}" for e in errors))

    return True


# Валидация при импорте (опционально, можно закомментировать)
if config.DEBUG:
    try:
        validate_config()
    except ValueError as e:
        print(f"⚠️  Предупреждение конфигурации: {e}")
