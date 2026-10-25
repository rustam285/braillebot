"""
gui/theme.py

Material-оформление через qt-material (QSS-генератор).

THEME=system отключает qt-material — остаётся нативная Qt-тема,
самый лёгкий режим для слабых машин. При недоступности qt-material
приложение не падает, а продолжает работу с системной темой.
"""

from __future__ import annotations

from PySide6.QtGui import QFont

from config import config
from core.logger import setup_logger

logger = setup_logger(__name__)

MATERIAL_THEMES = {
    "light_blue": "light_blue.xml",
    "light_teal": "light_teal.xml",
    "dark_teal":  "dark_teal.xml",
    "dark_blue":  "dark_blue.xml",
}


def apply_theme(app) -> bool:
    """
    Применяет тему к QApplication. Возвращает True, если qt-material
    применён; False — работаем с системной темой Qt.
    """
    # Крупный базовый шрифт — важно для слабовидящих; масштаб из .env
    font = QFont("Segoe UI")
    font.setPointSizeF(10.5 * config.FONT_SCALE)
    app.setFont(font)

    theme_file = MATERIAL_THEMES.get(config.THEME)
    if theme_file is None:
        logger.info(f"Тема {config.THEME!r}: системная Qt (qt-material отключён)")
        return False

    try:
        # qt_material должен импортироваться после PySide — импорт здесь
        from qt_material import apply_stylesheet
        apply_stylesheet(
            app,
            theme=theme_file,
            extra={"font-family": "Segoe UI"},
        )
        logger.info(f"Применена material-тема: {theme_file}")
        return True
    except Exception as e:
        logger.warning(f"qt-material недоступен ({e}) — системная тема Qt")
        return False
