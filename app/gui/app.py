"""
gui/app.py

Точка входа GUI: QApplication, Material-тема, главное окно.

mode:
    "menu"      — главное меню (по умолчанию)
    "free"      — тренажёр, свободный набор
    "dictation" — тренажёр, сразу диктант (ввод кода ученика)
    "admin"     — панель администратора преподавателя
"""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from config import config
from core.logger import setup_logger
from database.connection import close_all_connections
from database.db_worker import shutdown_db_worker
from .theme import apply_theme

logger = setup_logger(__name__)


def _shutdown_on_quit() -> None:
    """Порядок обязателен: сначала останавливается поток БД и текущая
    задача дорабатывает до конца, только потом закрываются пулы — иначе
    closeall() закрыл бы соединение под ногами живой задачи. Собственная
    подписка воркера на aboutToQuit подключается позже этой и становится
    no-op (T-21)."""
    shutdown_db_worker()
    close_all_connections()


def run(mode: str = "menu") -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Брайль Бот")
    app.setOrganizationName("Braille Bot")
    apply_theme(app)

    # Пулы закрываются по aboutToQuit, а не только через atexit: выход
    # из exec() не должен оставлять соединения на период разрушения
    # виджетов (T-21)
    app.aboutToQuit.connect(_shutdown_on_quit)

    if mode == "admin":
        from .admin_panel import AdminPanel
        window = AdminPanel()
    else:
        from .main_window import MainWindow
        window = MainWindow(mode=mode)

    window.show()
    logger.info(f"GUI запущен (режим: {mode}, тема: {config.THEME})")
    return app.exec()
