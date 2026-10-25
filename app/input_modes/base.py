"""
input_modes/base.py

Абстрактный базовый класс для всех режимов ввода.
Каждый режим знает свой KEY_MAP и как себя объявить.
"""

from __future__ import annotations
import pygame


class BaseInputMode:
    # Переопределяется в каждом подклассе
    # { pygame_key: (pin_value, circle_index) }
    KEY_MAP: dict[int, tuple[int, int]] = {}

    def name(self) -> str:
        """Название режима для отображения."""
        raise NotImplementedError

    def announce(self) -> str:
        """Фраза для TTS при переключении на этот режим."""
        raise NotImplementedError

    def get_map(self) -> dict[int, tuple[int, int]]:
        return self.KEY_MAP