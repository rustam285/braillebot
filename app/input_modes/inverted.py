"""
input_modes/inverted.py — инвертированный numpad-режим.

Numpad:   8→точка1  7→точка4
          5→точка2  4→точка5
          2→точка3  1→точка6
"""

from pygame.locals import K_KP7, K_KP4, K_KP1, K_KP8, K_KP5, K_KP2
from .base import BaseInputMode


class InvertedMode(BaseInputMode):
    KEY_MAP = {
        K_KP8: (1,      0),
        K_KP5: (10,     1),
        K_KP2: (100,    2),
        K_KP7: (1000,   3),
        K_KP4: (10000,  4),
        K_KP1: (100000, 5),
    }

    def name(self)     -> str: return "inverted"
    def announce(self) -> str: return "Инвертированный ввод с цифровой клавиатуры"