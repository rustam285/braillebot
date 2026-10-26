"""
gui/theme.py

Оформление приложения. По умолчанию — тема high_contrast
(чёрный фон / белый текст / жёлтый акцент): приложение для
слабовидящих, контраст важнее декоративности Material.

THEME=system отключает оформление — остаётся нативная Qt-тема,
самый лёгкий режим для слабых машин. Material-темы qt-material
(light_blue и др.) по-прежнему доступны через THEME в .env.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette

from config import config
from core.logger import setup_logger

logger = setup_logger(__name__)

MATERIAL_THEMES = {
    "light_blue": "light_blue.xml",
    "light_teal": "light_teal.xml",
    "dark_teal":  "dark_teal.xml",
    "dark_blue":  "dark_blue.xml",
}

# Высокий контраст: белый на чёрном (21:1), акцент/фокус — жёлтый
# #FFD400 на чёрном (~14:1). Толстые рамки и жирные кнопки — чтобы
# элементы были различимы при остаточном зрении
HIGH_CONTRAST_QSS = """
QWidget {
    background-color: #000000;
    color: #FFFFFF;
}

QLabel {
    background: transparent;
    color: #FFFFFF;
}

QPushButton {
    background-color: #000000;
    color: #FFFFFF;
    border: 3px solid #FFFFFF;
    border-radius: 6px;
    padding: 10px 20px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #FFFFFF;
    color: #000000;
}
QPushButton:focus, QPushButton:pressed {
    background-color: #FFD400;
    color: #000000;
    border: 3px solid #FFFFFF;
}
QPushButton:disabled {
    color: #999999;
    border-color: #999999;
}

QLineEdit {
    background-color: #000000;
    color: #FFFFFF;
    border: 3px solid #FFFFFF;
    border-radius: 4px;
    padding: 6px 10px;
    selection-background-color: #FFD400;
    selection-color: #000000;
}
QLineEdit:focus {
    border: 3px solid #FFD400;
}

QTableView, QTableWidget {
    background-color: #000000;
    color: #FFFFFF;
    gridline-color: #FFFFFF;
    border: 2px solid #FFFFFF;
    selection-background-color: #FFD400;
    selection-color: #000000;
}
QHeaderView::section {
    background-color: #000000;
    color: #FFFFFF;
    border: 2px solid #FFFFFF;
}

QComboBox {
    background-color: #000000;
    color: #FFFFFF;
    border: 2px solid #FFFFFF;
    padding: 4px 8px;
    selection-background-color: #FFD400;
    selection-color: #000000;
}
QComboBox QAbstractItemView {
    background-color: #000000;
    color: #FFFFFF;
    border: 2px solid #FFFFFF;
    selection-background-color: #FFD400;
    selection-color: #000000;
}

QMessageBox {
    background-color: #000000;
}
QMessageBox QLabel {
    color: #FFFFFF;
}
"""


def _apply_high_contrast(app) -> None:
    """Чёрно-бело-жёлтая палитра + QSS. Палитра нужна виджетам, которых
    нет в QSS (например, выделение в стандартных диалогах)."""
    pal = QPalette()
    black, white, yellow = QColor("#000000"), QColor("#FFFFFF"), QColor("#FFD400")
    for role in (
        QPalette.ColorRole.Window,
        QPalette.ColorRole.Base,
        QPalette.ColorRole.Button,
        QPalette.ColorRole.AlternateBase,
    ):
        pal.setColor(role, black)
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.ToolTipText,
    ):
        pal.setColor(role, white)
    pal.setColor(QPalette.ColorRole.ToolTipBase, black)
    pal.setColor(QPalette.ColorRole.Highlight, yellow)
    pal.setColor(QPalette.ColorRole.HighlightedText, black)
    pal.setColor(QPalette.ColorRole.Link, yellow)
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#888888"))
    app.setPalette(pal)
    app.setStyleSheet(HIGH_CONTRAST_QSS)


def apply_theme(app) -> bool:
    """
    Применяет тему к QApplication. Возвращает True, если применена
    high_contrast или qt-material; False — работаем с системной темой Qt.
    """
    # Крупный базовый шрифт — важно для слабовидящих; масштаб из .env
    font = QFont("Segoe UI")
    font.setPointSizeF(10.5 * config.FONT_SCALE)
    app.setFont(font)

    if config.THEME == "high_contrast":
        _apply_high_contrast(app)
        logger.info("Применена тема high_contrast (чёрный/белый/жёлтый)")
        return True

    theme_file = MATERIAL_THEMES.get(config.THEME)
    if theme_file is None:
        logger.info(f"Тема {config.THEME!r}: системная Qt (оформление отключено)")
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
