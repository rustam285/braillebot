"""
input_modes/horizontal.py — горизонтальный режим (Перкинс).

Левая рука:  s→точка1  d→точка2  f→точка3
Правая рука: j→точка4  k→точка5  l→точка6
"""

from pygame.locals import K_s, K_d, K_f, K_j, K_k, K_l
from .base import BaseInputMode


class HorizontalMode(BaseInputMode):
    KEY_MAP = {
        K_s: (1,      0),
        K_d: (10,     1),
        K_f: (100,    2),
        K_j: (1000,   3),
        K_k: (10000,  4),
        K_l: (100000, 5),
    }

    def name(self)     -> str: return "horizontal"
    def announce(self) -> str: return "Горизонтальный ввод, клавиши S D F и J K L"