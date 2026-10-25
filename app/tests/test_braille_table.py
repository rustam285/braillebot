"""
Тесты таблицы Брайля (recognition/braille_table.py).

pin-код — десятичная запись точек: точка 1 → 1, точка 2 → 10, …,
точка 6 → 100000; pin = сумма активных точек.
"""

from recognition import BRAILLE_TABLE, pin_to_char, is_valid
from recognition.braille_table import all_pins

import pytest


# Русский алфавит Брайля по ГОСТ Р 56832-2020
# (сверено с эталонной таблицей ru.wikipedia.org/wiki/Шрифт_Брайля)
GOST_RUSSIAN_BRAILLE = {
    "А": "1",     "Б": "12",    "В": "2456",  "Г": "1245",  "Д": "145",
    "Е": "15",    "Ё": "16",    "Ж": "245",   "З": "1356",  "И": "24",
    "Й": "12346", "К": "13",    "Л": "123",   "М": "134",   "Н": "1345",
    "О": "135",   "П": "1234",  "Р": "1235",  "С": "234",   "Т": "2345",
    "У": "136",   "Ф": "124",   "Х": "125",   "Ц": "14",    "Ч": "12345",
    "Ш": "156",   "Щ": "1346",  "Ъ": "12356", "Ы": "2346",  "Ь": "23456",
    "Э": "246",   "Ю": "1256",  "Я": "1246",
}


def dots_to_pin(dots: str) -> int:
    """«2456» → pin-код (точка i → 10^(i-1)); каждая цифра — номер точки."""
    pin = 0
    for d in dots:
        pin += 10 ** (int(d) - 1)
    return pin


class TestGOSTCompliance:
    """Таблица приложения обязана учить ребёнка правильному Брайлю."""

    @pytest.mark.parametrize("letter,dots", sorted(GOST_RUSSIAN_BRAILLE.items()))
    def test_letter_matches_gost(self, letter: str, dots: str):
        assert BRAILLE_TABLE[dots_to_pin(dots)] == letter, (
            f"Буква {letter}: ожидался pin {dots_to_pin(dots)} (точки {dots})"
        )

    def test_table_is_exactly_alphabet_and_space(self):
        expected = set(GOST_RUSSIAN_BRAILLE) | {" "}
        assert set(BRAILLE_TABLE.values()) == expected


class TestKnownLetters:
    """Избранные буквы с известными комбинациями точек."""

    def test_dot1_is_A(self):
        assert pin_to_char(1) == "А"          # точка 1

    def test_dots12_is_B(self):
        assert pin_to_char(11) == "Б"         # точки 1, 2

    def test_dots123_is_L(self):
        assert pin_to_char(111) == "Л"        # точки 1, 2, 3

    def test_dots145_is_O(self):
        assert pin_to_char(10101) == "О"      # точки 1, 4, 5

    def test_zero_is_space(self):
        assert pin_to_char(0) == " "


class TestUnknownPins:
    def test_impossible_digit_pin(self):
        # в pin-коде каждая цифра может быть только 0 или 1
        assert pin_to_char(12) == "?"

    def test_out_of_table(self):
        assert pin_to_char(100000) == "?"     # точка 6 отдельно — не буква

    def test_is_valid(self):
        assert is_valid(1) is True
        assert is_valid(12) is False
        assert is_valid(0) is True


class TestTableInvariants:
    """Инварианты кодировки, важные для распознавания с Arduino."""

    def test_table_size(self):
        # 33 буквы русского алфавита + пробел
        assert len(BRAILLE_TABLE) == 34

    def test_all_pins_unique(self):
        pins = all_pins()
        assert len(pins) == len(set(pins))

    def test_all_chars_distinct(self):
        chars = list(BRAILLE_TABLE.values())
        assert len(chars) == len(set(chars))

    def test_pins_are_binary_decimal(self):
        # каждая цифра pin-кода — 0 или 1 (иначе протокол Arduino сломан)
        for pin in all_pins():
            assert set(str(pin)) <= {"0", "1"}, f"Некорректный pin: {pin}"

    def test_max_pin_six_digits(self):
        assert max(all_pins()) <= 111111
