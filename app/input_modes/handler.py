"""
input_modes/handler.py

InputHandler — состояние текущего нажатого символа.
ModeManager  — переключение между тремя режимами ввода.
"""

from __future__ import annotations
from .normal     import NormalMode
from .inverted   import InvertedMode
from .horizontal import HorizontalMode
from .base       import BaseInputMode
from speech.tts  import TTSWorker

# Порядок переключения по Tab
_MODES: list[BaseInputMode] = [
    NormalMode(),
    InvertedMode(),
    HorizontalMode(),
]


class InputHandler:
    """Накапливает pin текущего символа, следит за повторными нажатиями."""

    def __init__(self):
        self.pin: int       = 0
        self._pressed: set  = set()

    def press(self, key: str, key_map: dict) -> int | None:
        """
        Обрабатывает нажатие клавиши (нейтральное имя, см. base.py).
        Возвращает circle_index если клавиша брайлевская, иначе None.
        """
        if key in key_map and key not in self._pressed:
            pin_value, circle_idx = key_map[key]
            self.pin += pin_value
            self._pressed.add(key)
            return circle_idx
        return None

    def reset(self):
        self.pin = 0
        self._pressed.clear()


class ModeManager:
    """Переключает режимы ввода, объявляет смену через TTS."""

    def __init__(self, tts: TTSWorker):
        self._tts   = tts
        self._index = 0          # начинаем с NormalMode

    @property
    def current(self) -> BaseInputMode:
        return _MODES[self._index]

    @property
    def key_map(self) -> dict:
        return self.current.get_map()

    @property
    def name(self) -> str:
        return self.current.name()

    def cycle(self) -> BaseInputMode:
        """Переключает на следующий режим по кругу, озвучивает."""
        self._index = (self._index + 1) % len(_MODES)
        self._tts.say(f"Режим ввода: {self.current.announce()}")
        return self.current

    def set_by_name(self, name: str):
        """Устанавливает режим по имени — используется из core.session."""
        for i, mode in enumerate(_MODES):
            if mode.name() == name:
                self._index = i
                return
        raise ValueError(f"Неизвестный режим: {name!r}")
