"""
input_modes/horizontal.py — горизонтальный режим (Перкинс).

Левая рука:  s→точка1  d→точка2  f→точка3
Правая рука: j→точка4  k→точка5  l→точка6
"""

from .base import BaseInputMode


class HorizontalMode(BaseInputMode):
    KEY_MAP = {
        "s": (1,      0),
        "d": (10,     1),
        "f": (100,    2),
        "j": (1000,   3),
        "k": (10000,  4),
        "l": (100000, 5),
    }

    def name(self)     -> str: return "horizontal"
    def announce(self) -> str: return "Горизонтальный ввод, клавиши S D F и J K L"
