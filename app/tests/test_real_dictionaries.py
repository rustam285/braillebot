"""
Проверки РЕАЛЬНОГО словаря приложения (dictionaries/data.py) и его
согласованности с таблицей Брайля. Импорт dictionaries инициализирует
pygame и загружает звуки — если pygame/аудио недоступны, тесты
пропускаются (алгоритмические тесты см. в test_queue_builder.py).
"""

from pathlib import Path

import pytest

try:
    from dictionaries import (
        dictations,
        letter_code_map,
        letters_for_dictations,
    )
    from recognition import BRAILLE_TABLE

    HAVE_PYGAME = True
except Exception:  # pygame не установлен либо нет аудиоустройства
    HAVE_PYGAME = False

pytestmark = pytest.mark.skipif(
    not HAVE_PYGAME, reason="pygame/аудио недоступны — словарь не импортируется"
)

APP_ROOT = Path(__file__).resolve().parent.parent


def test_dictation_structure():
    # «Начальный диктант» + буквы в фиксированном педагогическом порядке
    assert letters_for_dictations[0] == "Начальный диктант"
    assert letters_for_dictations == list(dictations.keys())
    assert len(dictations) >= 20


def test_every_word_letter_has_braille_code():
    # каждая буква каждого слова должна иметь pin-код, иначе диктант
    # упадёт при попытке озвучить/набрать букву
    for words in dictations.values():
        for word in words:
            for ch in word.lower():
                if ch == " ":
                    continue
                assert ch in letter_code_map, (
                    f"Буква {ch!r} из слова {word!r} отсутствует в letter_code_map"
                )


def test_two_braille_tables_are_consistent():
    # таблица букв дублирована в dictionaries/data.py (letter_code_map)
    # и recognition/braille_table.py — дубль не должен расходиться
    for letter, pin in letter_code_map.items():
        if letter == "пробел":
            continue
        assert letter.upper() == BRAILLE_TABLE[pin], (
            f"Расхождение таблиц для pin={pin}: "
            f"{letter.upper()} != {BRAILLE_TABLE.get(pin)}"
        )


def test_sound_files_exist_for_all_words():
    # у каждого слова диктанта должен быть .ogg (пробелы в именах — норма)
    for words in dictations.values():
        for word in words:
            path = APP_ROOT / "sounds" / "words" / f"{word}.ogg"
            assert path.exists(), f"Отсутствует звук слова: {path}"
