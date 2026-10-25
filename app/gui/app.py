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
from .theme import apply_theme

logger = setup_logger(__name__)


def run(mode: str = "menu") -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Брайль Бот")
    app.setOrganizationName("Braille Bot")
    apply_theme(app)

    if mode == "admin":
        from .admin_panel import AdminPanel
        window = AdminPanel()
    else:
        from .main_window import MainWindow
        window = MainWindow(mode=mode)

    window.show()
    logger.info(f"GUI запущен (режим: {mode}, тема: {config.THEME})")
    return app.exec()
