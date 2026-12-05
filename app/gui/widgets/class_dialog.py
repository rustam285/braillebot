"""
gui/widgets/class_dialog.py

Диалог выбора класса (ТЗ Этапа 3 §5): стрелки — выбор, Enter —
подтвердить, выбор озвучивается, Esc — выход без выбора. Показывается,
когда класс ученика не задан (или вне диапазона математики 1–4).

Переиспользуется этапом 4 «Предметы» — со своим списком классов
(классы, для которых есть материалы): конструктор принимает любой
список чисел.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QDialog, QLabel, QVBoxLayout

from speech.tts import get_tts
from config import config
from .voice_list import VoiceListWidget


class ClassDialog(QDialog):
    """Модальный выбор класса: список + озвучка каждого перемещения."""

    def __init__(self, classes: list[int], tts=None, parent=None):
        super().__init__(parent)
        self._classes = list(classes)
        self._tts = tts if tts is not None else get_tts()
        self.setWindowTitle("Выбор класса")
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 24, 32, 24)

        title = QLabel("Выберите ваш класс")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tf = QFont()
        tf.setPointSizeF(14 * config.FONT_SCALE)
        tf.setBold(True)
        title.setFont(tf)
        layout.addWidget(title)

        self.list = VoiceListWidget()
        lf = QFont()
        lf.setPointSizeF(18 * config.FONT_SCALE)
        lf.setBold(True)
        self.list.setFont(lf)
        self._connect_speech = None
        for klass in self._classes:
            self.list.addItem(f"{klass} класс")
        layout.addWidget(self.list, 1)

        hint = QLabel("Стрелки — выбор  |  Enter — подтвердить  |  Esc — выход")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hf = QFont()
        hf.setPointSizeF(9 * config.FONT_SCALE)
        hint.setFont(hf)
        layout.addWidget(hint)

        # Выбор до подписки: вход в диалог озвучивает инструкцию, а
        # первый пункт — только когда ученик тронет стрелки
        self.list.setCurrentRow(0)
        self.list.currentItemChanged.connect(self._say_item)
        self.list.itemActivated.connect(self.accept)

        # Голосом — инструкция (ТЗ §5); для NVDA тексты уже доступы
        self._tts.say(
            "Выберите ваш класс: стрелки — выбор, Enter — подтвердить"
        )

    def _say_item(self, current, _previous):
        if current is not None:
            self._tts.say(current.text())

    def selected(self) -> int | None:
        """Выбранный класс (None — выход по Esc)."""
        row = self.list.currentRow()
        if 0 <= row < len(self._classes):
            return self._classes[row]
        return None
