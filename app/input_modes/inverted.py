"""
input_modes/inverted.py — инвертированный numpad-режим
(для зеркально обученных учеников).

Numpad:   8→точка1  7→точка4
          5→точка2  4→точка5
          2→точка3  1→точка6
"""

from .base import BaseInputMode


class InvertedMode(BaseInputMode):
    KEY_MAP = {
        "kp_8": (1,      0),
        "kp_5": (10,     1),
        "kp_2": (100,    2),
        "kp_7": (1000,   3),
        "kp_4": (10000,  4),
        "kp_1": (100000, 5),
    }

    def name(self)     -> str: return "inverted"
    def announce(self) -> str: return "Инвертированный ввод с цифровой клавиатуры"
