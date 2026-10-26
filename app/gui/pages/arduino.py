"""
gui/pages/arduino.py

Экран матрицы герконов: 6 точек + распознанная буква.
Порт arduino.py: чтение идёт через проверенный ArduinoReader
(pyserial, автопоиск «Arduino/CH340»), но опрос выполняет QTimer
10 раз в секунду вместо постоянного цикла перерисовки 30 FPS.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from audio import play_sound
from input_modes.arduino_input import ArduinoReader
from recognition import recognize
from resources import letters
from config import config


class ArduinoPage(QWidget):
    POLL_MS = 100   # частота опроса serial-порта

    def __init__(self, navigate, parent=None):
        super().__init__(parent)
        self._navigate = navigate
        self.reader: ArduinoReader | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 16, 24, 12)

        header = QHBoxLayout()
        back = QPushButton("← В меню")
        back.setObjectName("backButton")
        # Мышь для преподавателя; из клавиатурного потока ученика исключена
        back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        back.clicked.connect(lambda: self._navigate("menu"))
        header.addWidget(back)
        header.addStretch(1)
        outer.addLayout(header)

        body = QHBoxLayout()

        # Точки — слева (как в тренажёре), буква — в центре оставшейся
        # площади: подсветка точек не перекрывает результат распознавания
        from ..widgets import BrailleDotsWidget
        self.dots = BrailleDotsWidget(dot_ratio=0.05)
        self.dots.setMaximumWidth(320)
        body.addWidget(self.dots, 0, Qt.AlignmentFlag.AlignVCenter)

        self.letter_label = QLabel("")
        self.letter_label.setObjectName("bigLetter")
        self.letter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.letter_label.setMinimumWidth(220)
        from PySide6.QtGui import QFont
        big = QFont()
        big.setPointSizeF(48)
        big.setBold(True)
        self.letter_label.setFont(big)
        body.addWidget(self.letter_label, 1)
        outer.addLayout(body, 1)

        footer = QHBoxLayout()
        self.status_label = QLabel("")
        self.status_label.setObjectName("hintLabel")
        footer.addWidget(self.status_label, 1)
        reconnect = QPushButton("Переподключить")
        reconnect.setAutoDefault(False)
        reconnect.clicked.connect(self.connect_arduino)
        footer.addWidget(reconnect)
        outer.addLayout(footer)

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(self.POLL_MS)
        self.poll_timer.timeout.connect(self._poll)

    # ── Serial ────────────────────────────────────────────────────
    def connect_arduino(self):
        if self.reader:
            self.reader.close()
            self.reader = None
        self.reader = ArduinoReader()   # автопоиск порта, fallback COM3
        if self.reader.connected:
            self.status_label.setText(
                f"Матрица подключена · {config.ARDUINO_BAUD_RATE} бод"
            )
        else:
            self.status_label.setText(
                "Arduino не найдена — проверьте USB-подключение (драйвер CH340)"
            )

    def _poll(self):
        if not self.reader or not self.reader.connected:
            return
        result = self.reader.read()
        if result is None:
            return
        pin, letter = result
        # pin — десятичная запись битов (точка N -> 10^(N-1)); в строке
        # str(pin) слева оказывается СТАРШИЙ разряд (точка 6), а виджет
        # ждёт индекс 0 = точка 1 (BRAILLE_DOT_POSITIONS[0] — «Точка 1»),
        # поэтому строку разворачиваем
        self.dots.set_pattern(str(pin).zfill(6)[::-1])
        if letter != "?":
            if pin in letters:
                play_sound(letters[pin].sound)
            self.letter_label.setText(f"Буква {letter}")
        else:
            self.letter_label.setText("")

    # ── Жизненный цикл страницы ───────────────────────────────────
    def showEvent(self, event):
        self.connect_arduino()
        self.poll_timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        self.poll_timer.stop()
        if self.reader:
            self.reader.close()
            self.reader = None
        super().hideEvent(event)
