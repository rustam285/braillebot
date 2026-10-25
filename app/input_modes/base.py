"""
input_modes/base.py

Абстрактный базовый класс для всех режимов ввода.
Каждый режим знает свой KEY_MAP и как себя объявить.

Клавиши задаются нейтральными именами ("kp_7", "s", "kp_enter"),
которые каждый GUI мапит на свои коды — пакет не зависит от фреймворка.
"""

from __future__ import annotations


class BaseInputMode:
    # Переопределяется в каждом подклассе
    # { имя_клавиши: (pin_value, circle_index) }
    KEY_MAP: dict[str, tuple[int, int]] = {}

    def name(self) -> str:
        """Название режима для отображения."""
        raise NotImplementedError

    def announce(self) -> str:
        """Фраза для TTS при переключении на этот режим."""
        raise NotImplementedError

    def get_map(self) -> dict[str, tuple[int, int]]:
        return self.KEY_MAP
