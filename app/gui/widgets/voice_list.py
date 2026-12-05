"""
gui/widgets/voice_list.py

Список для озвученного выбора незрячим учеником (ТЗ Этапа 3 §5):
стрелки (вверх/вниз/влево/вправо) двигают выбор с ЗАВОРОТОМ — каждое
нажатие стрелки меняет пункт и потому произносится, ни одно нажатие не
«молчит» (доступность §4.1); Enter активирует текущий пункт. Озвучку
делает потребитель: сигнал обычного QListWidget currentItemChanged
приходит и при программной смене строки.

Используется выбором тренировки на экране «Математика» и диалогом
выбора класса (переиспользуется этапом 4 «Предметы»).
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QListWidget


class VoiceListWidget(QListWidget):
    """QListWidget с заворотом стрелок и активацией по Enter.

    Стандартный QListWidget на границе списка молчит (стрелка на
    последнем пункте ничего не меняет — для незрячего это неотличимо
    от зависания); заворот делает каждое нажатие озвученным."""
    _ARROWS = {
        Qt.Key.Key_Up:    -1,
        Qt.Key.Key_Down:   1,
        Qt.Key.Key_Left:  -1,
        Qt.Key.Key_Right:  1,
    }

    def keyPressEvent(self, event):
        key = event.key()
        if key in self._ARROWS and self.count() > 1:
            row = (self.currentRow() + self._ARROWS[key]) % self.count()
            self.setCurrentRow(row)
            event.accept()
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            index = self.currentIndex()
            if index.isValid():
                self.activated.emit(index)
            event.accept()
            return
        super().keyPressEvent(event)
