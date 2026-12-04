"""
Тесты математической таблицы Брайля (recognition/math_table.py)
и режима распознавания как параметра (recognizer.resolve).

Эталон — таблица из ТЗ Этапа 1 §1 (ГОСТ Р 58511-2019): 20 pin-кодов
(цифровой знак, цифры 0–9, знаки + − × ÷ = > < ( )). Буквенная таблица
при этом не меняется: 12 пересечений (10 цифр + «>»=О + «<»=Э)
решаются режимом, а не правкой букв.
"""

import pytest

from recognition import resolve, recognize, BRAILLE_TABLE
from recognition.math_table import (
    MATH_TABLE, MATH_PHRASES, math_phrase, math_speech, all_math_pins,
)


# Эталон из ТЗ Этапа 1 §1: символ → точки. Сверка «цифра = точки»
TZ_MATH_SYMBOLS = {
    "⠼": "3456",   # цифровой знак
    "1": "1",  "2": "12", "3": "14",  "4": "145", "5": "15",
    "6": "124", "7": "1245", "8": "125", "9": "24", "0": "245",
    "+": "235", "−": "36", "×": "236", "÷": "256", "=": "2356",
    ">": "135", "<": "246", "(": "126", ")": "345",
}

# Пересечения с буквенной таблицей: pin → (цифра/знак, буква).
# Ровно 12: 10 цифр + «>»=О + «<»=Э (ТЗ Этапа 1 §5, п. 1)
TZ_CONFLICTS = {
    1:      ("1", "А"),
    11:     ("2", "Б"),
    1001:   ("3", "Ц"),
    11001:  ("4", "Д"),
    10001:  ("5", "Е"),
    1011:   ("6", "Ф"),
    11011:  ("7", "Г"),
    10011:  ("8", "Х"),
    1010:   ("9", "И"),
    11010:  ("0", "Ж"),
    10101:  (">", "О"),
    101010: ("<", "Э"),
}


def dots_to_pin(dots: str) -> int:
    """«2456» → pin-код (точка i → 10^(i-1)); каждая цифра — номер точки."""
    pin = 0
    for d in dots:
        pin += 10 ** (int(d) - 1)
    return pin


class TestTZCompliance:
    """Все 20 символов обязаны стоять на точках из ТЗ (ГОСТ Р 58511-2019)."""

    @pytest.mark.parametrize("symbol,dots", sorted(TZ_MATH_SYMBOLS.items()))
    def test_symbol_matches_tz(self, symbol: str, dots: str):
        assert MATH_TABLE[dots_to_pin(dots)] == symbol, (
            f"Символ {symbol!r}: ожидался pin {dots_to_pin(dots)} (точки {dots})"
        )

    def test_table_size(self):
        # цифровой знак + 10 цифр + 9 знаков = 20 записей
        assert len(MATH_TABLE) == 20

    def test_all_pins_unique(self):
        pins = all_math_pins()
        assert len(pins) == len(set(pins))

    def test_all_chars_distinct(self):
        chars = list(MATH_TABLE.values())
        assert len(chars) == len(set(chars))

    def test_pins_are_binary_decimal(self):
        # каждая цифра pin-кода — 0 или 1 (протокол Arduino)
        for pin in all_math_pins():
            assert set(str(pin)) <= {"0", "1"}, f"Некорректный pin: {pin}"

    def test_space_pin_absent(self):
        # пробела в математическом режиме не существует (решение этапа 0)
        assert 0 not in MATH_TABLE


class TestConflictsWithLetters:
    """Ровно 12 пересечений с буквенной таблицей — конфликт решает режим."""

    def test_exactly_twelve_shared_pins(self):
        shared = set(MATH_TABLE) & set(BRAILLE_TABLE)
        assert shared == set(TZ_CONFLICTS), (
            f"ожидалось ровно 12 пересечений, получено {len(shared)}: {shared}"
        )

    @pytest.mark.parametrize("pin,math_symb,letter", sorted(
        (p, m, l) for p, (m, l) in TZ_CONFLICTS.items()))
    def test_conflict_pin_gives_both(self, pin: int, math_symb: str, letter: str):
        assert MATH_TABLE[pin] == math_symb
        assert BRAILLE_TABLE[pin] == letter

    def test_non_conflicting_pins_are_not_letters(self):
        # остальные 8 pin-кодов в буквенной таблице отсутствуют
        rest = set(MATH_TABLE) - set(TZ_CONFLICTS)
        assert len(rest) == 8
        for pin in rest:
            assert pin not in BRAILLE_TABLE, pin

    def test_no_letter_chars_in_math_values(self):
        # мат-режим не выдаёт букв: пересечение значений таблиц пустое
        assert set(MATH_TABLE.values()) & set(BRAILLE_TABLE.values()) == set()


class TestRecognitionModeParameter:
    """Режим — параметр резолвера: одна комбинация даёт букву в буквенном
    режиме и цифру/знак — в математическом (все 20, параметризованно)."""

    @pytest.mark.parametrize("pin,symbol", sorted(MATH_TABLE.items()))
    def test_math_mode_resolves_symbol(self, pin: int, symbol: str):
        assert resolve(pin, MATH_TABLE) == symbol

    @pytest.mark.parametrize("pin,letter", sorted(
        (p, l) for p, l in BRAILLE_TABLE.items() if p in MATH_TABLE))
    def test_letter_mode_unchanged_for_conflicts(self, pin: int, letter: str):
        # режим по умолчанию — буквенный: существующее поведение на месте
        assert resolve(pin) == letter
        assert recognize(pin) == letter

    def test_unknown_pin_question_in_both_modes(self):
        # точки 1+3 = К в буквенном режиме, в мат-режиме — ошибка (ТЗ §5.5)
        pin = dots_to_pin("13")
        assert BRAILLE_TABLE[pin] == "К"
        assert resolve(pin, MATH_TABLE) == "?"
        assert resolve(pin) == "К"

    def test_math_only_pin_unknown_in_letter_mode(self):
        # точки 235 («+») в буквенном режиме — не-буква
        pin = dots_to_pin("235")
        assert resolve(pin, MATH_TABLE) == "+"
        assert resolve(pin) == "?"


class TestSpeech:
    """Озвучка: фраза для каждого символа и чтение числа целиком."""

    @pytest.mark.parametrize("pin", sorted(MATH_TABLE))
    def test_every_symbol_has_phrase(self, pin: int):
        assert MATH_PHRASES[MATH_TABLE[pin]] == math_phrase(pin)

    def test_phrases_cover_exactly_table_chars(self):
        assert set(MATH_PHRASES) == set(MATH_TABLE.values())

    @pytest.mark.parametrize("typed,expected", [
        ("",          ""),
        ("15",        "15"),             # число целиком, цифрами (SAPI: «пятнадцать»)
        ("123",       "123"),
        ("12+3",      "12 плюс 3"),
        ("2+",        "2 плюс"),
        ("⠼15",       "цифровой знак 15"),
        ("×=",        "умножить равно"),
        ("(1−1)",     "открыть скобку 1 минус 1 закрыть скобку"),
        (">5<",       "больше 5 меньше"),
        ("1÷5=",      "1 разделить 5 равно"),
    ])
    def test_math_speech(self, typed: str, expected: str):
        assert math_speech(typed) == expected

    def test_digits_grouped_until_sign(self):
        # «1» «5» подряд — одно число, после знака — новое
        assert math_speech("15+16") == "15 плюс 16"
