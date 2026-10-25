"""
input_modes/normal.py — прямой numpad-режим.

Numpad:   7→точка1  8→точка4
          4→точка2  5→точка5
          1→точка3  2→точка6
"""

from .base import BaseInputMode


class NormalMode(BaseInputMode):
    KEY_MAP = {
        "kp_7": (1,      0),
        "kp_4": (10,     1),
        "kp_1": (100,    2),
        "kp_8": (1000,   3),
        "kp_5": (10000,  4),
        "kp_2": (100000, 5),
    }

    def name(self)     -> str: return "normal"
    def announce(self) -> str: return "Обычный ввод с цифровой клавиатуры"
