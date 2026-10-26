"""
gui/widgets/braille_dots.py

Шесть кружков Брайля с подсветкой активных точек.
Замена pygame.draw.circle из BrailleAppAdaptive/arduino.py.
"""

from __future__ import annotations

from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from config import config

# Максимальный контраст для слабовидящих: активная точка — жёлтая с
# чёрной обводкой, неактивная — тёмная с белой обводкой (видна на любом
# фоне и не путается с активной)
ACTIVE_FILL    = QColor("#FFD400")
ACTIVE_BORDER  = QColor("#000000")
INACTIVE_FILL  = QColor("#2E2E2E")
INACTIVE_BORDER = QColor("#FFFFFF")


class BrailleDotsWidget(QWidget):
    """
    Отображает 6 точек; позиции и радиус пересчитываются от размеров
    виджета (доли из config.BRAILLE_DOT_POSITIONS), как в pygame-версии.
    """

    def __init__(self, parent=None, dot_ratio: float | None = None):
        super().__init__(parent)
        self._active = [False] * 6
        self._dot_ratio = dot_ratio or config.BRAILLE_CIRCLE_RADIUS_RATIO
        self.setMinimumSize(240, 320)

    # ── Управление состоянием ─────────────────────────────────────
    def highlight(self, idx: int):
        """Подсветить точку (индекс 0..5) поверх текущих."""
        if 0 <= idx < 6:
            self._active[idx] = True
            self.update()

    def set_pattern(self, pattern: str):
        """Задать состояние всеми шестью битами ('101000')."""
        self._active = [
            ch == "1" for ch in pattern.ljust(6, "0")[:6]
        ]
        self.update()

    def clear_dots(self):
        self._active = [False] * 6
        self.update()

    def active_pins(self) -> list[bool]:
        return list(self._active)

    # ── Отрисовка ─────────────────────────────────────────────────
    def sizeHint(self) -> QSize:
        return QSize(300, 400)

    def _positions(self) -> list[tuple[int, int, int]]:
        w, h = self.width(), self.height()
        radius = int(w * self._dot_ratio)
        return [
            (int(w * x), int(h * y), radius)
            for x, y in config.BRAILLE_DOT_POSITIONS
        ]

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        for i, (x, y, r) in enumerate(self._positions()):
            active = self._active[i]
            painter.setPen(
                QPen(ACTIVE_BORDER if active else INACTIVE_BORDER, 3)
            )
            painter.setBrush(ACTIVE_FILL if active else INACTIVE_FILL)
            painter.drawEllipse(x - r, y - r, r * 2, r * 2)

        painter.end()
