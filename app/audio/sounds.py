"""
audio/sounds.py

Системные звуковые фразы приложения (готовые записи .ogg из sounds/).
Индексы исторически фиксированы кодом — им даны имена через класс S,
порядок списка менять нельзя.
"""

import os
import sys

from .backend import SoundRef


def _res_base() -> str:
    """Базовая папка ресурсов: от модуля или _MEIPASS в exe."""
    if getattr(sys, "frozen", False):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _s(name: str) -> SoundRef:
    return SoundRef(os.path.join(_res_base(), "sounds", name))


class S:
    """Именованные индексы списка sounds (порядок неизменен)."""
    DONE            = 0   # «диктант завершён»
    TYPE_LETTER     = 1   # «наберите букву»
    TYPE_WORD       = 2   # «наберите слово»
    RETYPE          = 3   # «набрать букву заново»
    WRONG           = 4   # «неправильно»
    RIGHT           = 5   # «правильно»
    ANNOUNCE_LETTER = 6   # «сейчас будет диктант на букву»
    STOP_HINT       = 7   # «чтобы остановить… наберите слово стоп»
    ANNOUNCE_INIT   = 8   # «сейчас будет начальный диктант»
    ENTER_CODE      = 9   # «введите свой код ученика»


sounds = [
    _s("диктант завершён.ogg"),               # S.DONE
    _s("наберите букву.ogg"),                 # S.TYPE_LETTER
    _s("наберите слово.ogg"),                 # S.TYPE_WORD
    _s("набрать букву заново.ogg"),           # S.RETYPE
    _s("неправильно.ogg"),                    # S.WRONG
    _s("правильно.ogg"),                      # S.RIGHT
    _s("сейчас будет диктант на букву.ogg"),  # S.ANNOUNCE_LETTER
    _s("чтобы остановить программу наберите слово стоп.ogg"),  # S.STOP_HINT
    _s("сейчас будет начальный диктант.ogg"), # S.ANNOUNCE_INIT
    _s("введите свой код ученика.ogg"),       # S.ENTER_CODE
]
