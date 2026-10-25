"""
dictionaries/ — словарь диктантов и таблицы соответствия букв.

Данные чистые (без GUI/аудио). Для совместимости с кодом, который
исторически брал звуки отсюда, переэкспортируются audio.play_sound
и audio.sounds.sounds.
"""

from .data import (
    letter_code_map, dictations, letters_for_dictations, letter_map
)
from audio import play_sound, sounds

__all__ = [
    "letter_code_map", "dictations", "letters_for_dictations",
    "letter_map", "sounds", "play_sound",
]
