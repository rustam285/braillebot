"""
gui/pages/menu.py

Главное меню: 4 крупные кнопки. Замена ui/main_menu.py (pygame):
кнопки — настоящие QPushButton (доступны Tab/Enter и скринридерам),
переходы — внутрипроцессные, без subprocess (работает в exe).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QLabel, QPushButton, QVBoxLayout, QWidget,
)

from config import config

# Подписи и доступные действия; VK-адрес тот же, что в core/router.py
VK_URL = "https://vk.com/brailleadaptive"


class MenuPage(QWidget):
    def __init__(self, navigate, parent=None):
        super().__init__(parent)
        self._navigate = navigate

        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 36, 48, 28)
        layout.setSpacing(0)

        title = QLabel("Брайль — главное меню")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setObjectName("menuTitle")
        f = QFont()
        f.setPointSizeF(20 * config.FONT_SCALE)
        f.setBold(True)
        title.setFont(f)
        layout.addWidget(title)
        layout.addSpacing(28)

        buttons = [
            ("1. Матрица герконов", "Матрица герконов",
             lambda: navigate("arduino")),
            ("2. Цифровая клавиатура", "Цифровая клавиатура, свободный набор",
             lambda: navigate("trainer", mode="free")),
            ("3. Модуль диктантов", "Модуль диктантов",
             lambda: navigate("trainer", mode="dictation")),
            ("4. Прогресс учеников (VK)", "Прогресс учеников, открыть ВКонтакте",
             self._open_vk),
        ]
        for i, (label, accessible, action) in enumerate(buttons):
            btn = QPushButton(label)
            btn.setObjectName(f"menuButton{i + 1}")
            btn.setMinimumHeight(64)
            btn.setAutoDefault(False)
            bf = QFont()
            bf.setPointSizeF(13 * config.FONT_SCALE)
            btn.setFont(bf)
            btn.clicked.connect(action)
            # Имя для скринридера (NVDA читает подпись, дублируем явно)
            btn.setAccessibleName(accessible)
            layout.addWidget(btn)
            layout.addSpacing(14)
            # Alt+1…4 — быстрый выбор без мыши
            QShortcut(QKeySequence(f"Alt+{i + 1}"), self, activated=action)

        layout.addStretch(1)

        hint = QLabel(
            "Tab — переход по кнопкам  |  Пробел или Enter — выбор  |  Alt+1…4 — быстрый выбор"
        )
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setObjectName("menuHint")
        hf = QFont()
        hf.setPointSizeF(9 * config.FONT_SCALE)
        hint.setFont(hf)
        layout.addWidget(hint)

    def keyPressEvent(self, event):
        # QPushButton в Qt нажимается пробелом; Enter зарезервирован для
        # default-кнопки, которой в меню нет — активируем сфокусированную
        # сами, иначе клавиша «Enter» ничего не делает (ошибка UX)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focused = self.focusWidget()
            if isinstance(focused, QPushButton):
                focused.click()
                return
        super().keyPressEvent(event)

    def _open_vk(self):
        from PySide6.QtGui import QDesktopServices, QUrl
        QDesktopServices.openUrl(QUrl(VK_URL))
