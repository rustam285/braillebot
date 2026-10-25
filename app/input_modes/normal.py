"""
input_modes/normal.py — прямой numpad-режим.

Numpad:   7→точка1  8→точка4
          4→точка2  5→точка5
          1→точка3  2→точка6
"""

from pygame.locals import K_KP7, K_KP4, K_KP1, K_KP8, K_KP5, K_KP2
from .base import BaseInputMode


class NormalMode(BaseInputMode):
    KEY_MAP = {
        K_KP7: (1,      0),
        K_KP4: (10,     1),
        K_KP1: (100,    2),
        K_KP8: (1000,   3),
        K_KP5: (10000,  4),
        K_KP2: (100000, 5),
    }

    def name(self)     -> str: return "normal"
    def announce(self) -> str: return "Обычный ввод с цифровой клавиатуры"