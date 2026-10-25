"""
gui/widgets/word_view.py

Отображение набранного слова PNG-буквами с переносом по ширине.
Замена reading/free_mode.py (там же хранилась логика накопления —
она переехала в TrainerPage, виджет только рисует).
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget

LETTER_HEIGHT = 96      # высота буквы на экране, px
SPACING = 6             # зазор между буквами, px
LINE_SPACING = 10       # межстрочный интервал, px


class WordView(QWidget):
    """Рисует слово из QPixmap-букв, переносит строки по ширине."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._word: list[tuple[int, str]] = []   # (pin, char)
        self._pixmaps: dict[int, QPixmap] = {}   # кэш pin → pixmap
        self._paths: dict[int, str] = {}         # pin → путь PNG
        self.setMinimumHeight(LETTER_HEIGHT + LINE_SPACING)
        self.setMinimumWidth(200)

    def set_image_paths(self, paths: dict[int, str]):
        """Словарь pin → путь PNG (из resources.images)."""
        self._paths = dict(paths)
        self._pixmaps.clear()

    def _pixmap(self, pin: int) -> QPixmap | None:
        if pin in self._pixmaps:
            return self._pixmaps[pin]
        path = self._paths.get(pin)
        if not path:
            return None
        pm = QPixmap(path)
        if pm.isNull():
            return None
        pm = pm.scaledToHeight(
            LETTER_HEIGHT, Qt.TransformationMode.SmoothTransformation
        )
        self._pixmaps[pin] = pm
        return pm

    # ── Содержимое слова ──────────────────────────────────────────
    def append_letter(self, pin: int, _char: str):
        self._word.append((pin, _char))
        self._relayout()

    def pop_letter(self):
        if self._word:
            self._word.pop()
            self._relayout()

    def clear(self):
        self._word.clear()
        self._relayout()

    def is_empty(self) -> bool:
        return not self._word

    def text(self) -> str:
        """Набранное слово строкой (по сохранённым буквам)."""
        return "".join(char for _, char in self._word)

    # ── Геометрия ─────────────────────────────────────────────────
    def _rows(self) -> list[list[tuple[int, QPixmap | None]]]:
        """Разбивает слово на строки по ширине виджета."""
        rows: list[list] = [[]]
        x = 0
        for pin, char in self._word:
            pm = self._pixmap(pin)
            w = pm.width() if pm else LETTER_HEIGHT // 2
            if x + w > self.width() and rows[-1]:
                rows.append([])
                x = 0
            rows[-1].append((pin, char))
            x += w + SPACING
        return rows

    def _relayout(self):
        rows = self._rows()
        height = max(1, len(rows)) * (LETTER_HEIGHT + LINE_SPACING)
        self.setMinimumHeight(height)
        self.updateGeometry()
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(400, LETTER_HEIGHT + LINE_SPACING)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        y = 0
        for row in self._rows():
            # ширина строки — для центрирования
            widths = []
            for pin, _ in row:
                pm = self._pixmap(pin)
                widths.append(pm.width() if pm else LETTER_HEIGHT // 2)
            total = sum(widths) + SPACING * max(0, len(row) - 1)
            x = max(0, (self.width() - total) // 2)

            for (pin, _), w in zip(row, widths):
                pm = self._pixmap(pin)
                if pm:
                    painter.drawPixmap(QPoint(x, y), pm)
                x += w + SPACING
            y += LETTER_HEIGHT + LINE_SPACING
        painter.end()

    def resizeEvent(self, _):
        self._relayout()
