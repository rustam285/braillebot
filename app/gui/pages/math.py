"""
gui/pages/math.py

Экран «Математика»: свободный набор цифр и знаков точками Брайля в
математическом режиме распознавания (ГОСТ Р 58511-2019, этап 1 ТЗ).
Компоновка — как в тренажёре (точки слева, строка набора справа),
вывод набранного — крупный текст (PNG-цифр нет), матрица герконов —
poll-цикл как на экране «Матрица герконов»; протокол Arduino не
меняется (pin передаётся как есть и идёт общим путём pin).

Служебные клавиши — те же, что в свободном наборе букв (инвариант §4.1):
+ / Enter — добавить символ, Backspace — удалить последний, Esc —
сброс точек, «.» — прослушать набранное, «−» — ничего не делает.
Пробела в математическом наборе нет: пустой набор при добавлении —
озвученная подсказка «Наберите точки» (решение этапа 0).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from audio import play_sound
from audio.sounds import sounds, S
from input_modes import InputHandler, ModeManager
from input_modes.arduino_input import ArduinoReader
from recognition.math_table import MATH_TABLE, MATH_PHRASES, math_speech
from speech.tts import get_tts
from core.session import session
from config import config
from ..keys import neutral_name
from ..widgets import BrailleDotsWidget


class MathPage(QWidget):
    """Свободный набор цифр и знаков (математический режим)."""

    POLL_MS = 100   # частота опроса матрицы герконов

    def __init__(self, navigate, parent=None):
        super().__init__(parent)
        self._navigate = navigate
        self.tts   = get_tts()
        self.input = InputHandler()
        self.modes = ModeManager(self.tts)

        # Набранное: (pin, символ); pin храним для будущих этапов (этап 3
        # анализирует ответ: цифры/знаки), экрану достаточно символов
        self.symbols: list[tuple[int, str]] = []

        self.reader: ArduinoReader | None = None

        self._build_ui()

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(self.POLL_MS)
        self.poll_timer.timeout.connect(self._poll)

        # Автопереподключение матрицы — таймер-ОБЪЕКТ (не singleShot),
        # чтобы ручное «Переподключить» могло его отменить через stop()
        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setSingleShot(True)
        self._reconnect_timer.timeout.connect(self._reconnect)
        self._reconnect_delay_ms = 2000

    # ── UI ────────────────────────────────────────────────────────
    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 16, 24, 12)

        header = QHBoxLayout()
        back = QPushButton("← В меню")
        back.setObjectName("backButton")
        # Без табуляционного фокуса: случайное нажатие не должно уводить
        # с экрана посреди набора (как в тренажёре и на матрице)
        back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        back.clicked.connect(lambda: self._navigate("menu"))
        header.addWidget(back)
        header.addStretch(1)

        title = QLabel("Математика")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tf = QFont()
        tf.setPointSizeF(16 * config.FONT_SCALE)
        tf.setBold(True)
        title.setFont(tf)
        header.addWidget(title, 1)
        header.addStretch(1)
        outer.addLayout(header)

        # Точки — слева (как в тренажёре), набор — крупным текстом:
        # подсветка точек не перекрывает результат
        body = QHBoxLayout()
        body.addSpacing(24)

        self.dots = BrailleDotsWidget()
        self.dots.setMaximumWidth(420)
        body.addWidget(self.dots, 0, Qt.AlignmentFlag.AlignVCenter)

        self.result_label = QLabel("")
        self.result_label.setObjectName("mathResult")
        self.result_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_label.setWordWrap(True)
        self.result_label.setMinimumHeight(140)
        self.result_label.setAccessibleName("Набранное число")
        rf = QFont()
        rf.setPointSizeF(40 * config.FONT_SCALE)
        rf.setBold(True)
        self.result_label.setFont(rf)
        body.addWidget(self.result_label, 1)
        body.addSpacing(24)
        outer.addLayout(body, 1)

        self.hint_label = QLabel()
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)
        hf = QFont()
        hf.setPointSizeF(9 * config.FONT_SCALE)
        self.hint_label.setFont(hf)
        outer.addWidget(self.hint_label)

        footer = QHBoxLayout()
        self.status_label = QLabel("")
        self.status_label.setObjectName("hintLabel")
        footer.addWidget(self.status_label, 1)
        reconnect = QPushButton("Переподключить")
        reconnect.setAutoDefault(False)
        reconnect.clicked.connect(self.connect_arduino)
        footer.addWidget(reconnect)
        outer.addLayout(footer)

        self._update_hint()

    def _update_hint(self):
        if self.modes.name == "horizontal":
            self.hint_label.setText(
                "Enter — добавить символ  |  Backspace — удалить  |  Esc — сбросить точки\n"
                "G — прослушать символ  |  H — прослушать набранное  |  Tab — сменить раскладку"
            )
        else:
            self.hint_label.setText(
                "Numpad + — добавить символ  |  Backspace — удалить  |  Esc — сбросить точки\n"
                "Numpad Enter — прослушать символ  |  Numpad . — прослушать набранное  |  Tab — раскладка"
            )
        # «−» (отправить ответ) появится в режиме заданий этапа 3;
        # в свободном наборе её нет, как нет и «отправить слово» в буквах (Д-21)

    # ── Набранное ─────────────────────────────────────────────────
    def text(self) -> str:
        """Набранная строка символов."""
        return "".join(ch for _, ch in self.symbols)

    def _update_result(self):
        self.result_label.setText(self.text())

    # ── Операции с набранным (общий путь pin для клавиатуры и матрицы)
    def _add_symbol(self, pin: int):
        """Добавить символ по pin-коду: Numpad + / Enter «Перкинса» и
        события матрицы герконов приходят сюда одним путём."""
        if pin == 0:
            # Пробела в мат-наборе не существует (решение этапа 0):
            # пустой набор ничего не добавляет — озвученная подсказка
            self.tts.say("Наберите точки")
            return
        symbol = MATH_TABLE.get(pin)
        if symbol is None:
            # Не-буква мат-режима: поведение как в буквах (П-24) —
            # звук ошибки + фраза + сброс точек; набор не трогаем
            play_sound(sounds[S.WRONG])
            self.tts.say("Неправильно набрана буква")
            self.dots.clear_dots()
            return
        self.symbols.append((pin, symbol))
        self._update_result()
        # Готовых .ogg для цифр нет — озвучка TTS («пять», «плюс», …)
        self.tts.say(MATH_PHRASES[symbol])

    def _pop_symbol(self):
        """Backspace — удалить последний символ (как в буквах)."""
        if self.symbols:
            self.symbols.pop()
            self._update_result()

    def _preview_symbol(self, pin: int):
        """Прослушать текущую комбинацию, не добавляя (Numpad Enter / G)."""
        if pin == 0:
            self.tts.say("Точки не выбраны")
            return
        symbol = MATH_TABLE.get(pin)
        if symbol is not None:
            self.tts.say(MATH_PHRASES[symbol])
        else:
            self.tts.say("Неизвестная комбинация")

    def _speak_typed(self):
        """Numpad . / H — прослушать набранное: число читается целиком
        (цифрами — SAPI озвучивает «15» как «пятнадцать»), знаки словами."""
        if not self.symbols:
            self.tts.say("Набор пустой")
            return
        self.tts.say(math_speech(self.text()))

    def _clear_all(self):
        """Numpad 0 — очистить набранное (как в свободном наборе букв).
        Действие озвучено: молчаливая очистка для незрячего — как потеря."""
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._update_result()
        self.tts.say("Набор очищен")

    # ── Клавиатура ────────────────────────────────────────────────
    def keyPressEvent(self, event):
        if event.isAutoRepeat():
            event.ignore()
            return

        name = neutral_name(event)

        # Tab — смена раскладки (все три клавиатурные раскладки работают)
        if name == "tab":
            self.modes.cycle()
            session.input_mode = self.modes.name
            self.input.reset()
            self.dots.clear_dots()
            self._update_hint()
            return

        # Брайлевские точки
        idx = self.input.press(name, self.modes.key_map)
        if idx is not None:
            self.dots.highlight(idx)
            return

        # Управляющие клавиши — как в свободном наборе букв; «−» ничего
        # не делает (отправка ответа — режим заданий этапа 3)
        is_hz = self.modes.name == "horizontal"
        if is_hz:
            if name == "enter":
                self._add_symbol(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "backspace":
                self._pop_symbol()
            elif name == "escape":
                self.input.reset(); self.dots.clear_dots()
            elif name == "g":
                self._preview_symbol(self.input.pin)
            elif name == "h":
                self._speak_typed()
        else:
            if name == "kp_enter":
                self._preview_symbol(self.input.pin)
            elif name == "kp_plus":
                self._add_symbol(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "kp_period":
                self._speak_typed()
            elif name == "kp_0":
                self._clear_all()
            elif name == "backspace":
                self._pop_symbol()
            elif name == "escape":
                self.input.reset(); self.dots.clear_dots()

    # ── Матрица герконов (4-й способ ввода) ───────────────────────
    def connect_arduino(self):
        self._reconnect_timer.stop()   # отменить зависший автоповтор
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

    def _on_disconnected(self):
        # _poll зовёт этот метод каждые 100 мс: текст меняем только
        # при изменении, переподключение планируем один раз
        text = "Матрица отключена — проверьте USB-кабель"
        if self.status_label.text() != text:
            self.status_label.setText(text)
        if self.isVisible() and not self._reconnect_timer.isActive():
            self._reconnect_timer.start(self._reconnect_delay_ms)

    def _reconnect(self):
        if not self.isVisible():
            return
        self.connect_arduino()
        if self.reader and self.reader.connected:
            self._reconnect_delay_ms = 2000      # снова быстрый retry
        else:
            # нарастающий интервал: сканирование COM-портов не должно
            # дёргать GUI-поток каждые 2 с бесконечно
            self._reconnect_delay_ms = min(self._reconnect_delay_ms * 2, 8000)
            self._on_disconnected()

    def _poll(self):
        if not self.reader or not self.reader.connected:
            self._on_disconnected()
            return
        result = self.reader.read()
        if result is None:
            return
        pin, _letter = result
        # pin — десятичная запись битов (точка N -> 10^(N-1)); в строке
        # str(pin) слева оказывается СТАРШИЙ разряд (точка 6), а виджет
        # ждёт индекс 0 = точка 1, поэтому строку разворачиваем
        self.dots.set_pattern(str(pin).zfill(6)[::-1])
        # Событие матрицы идёт общим путём pin: распознавание в мат-режиме,
        # добавление символа и озвучка. Подсветка при валидном символе
        # остаётся зеркалом железа (магниты ещё поднесены), при не-букве
        # _add_symbol гасит её сам (сброс отвергнутого набора)
        self._add_symbol(pin)

    # ── Жизненный цикл страницы ────────────────────────────────────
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
