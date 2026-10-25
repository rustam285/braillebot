"""
Тесты распознавателя (recognition/recognizer.py): паттерн точек → pin → буква.

Протокол Arduino (braille04.ino + input_modes/arduino_input.py):
скетч упаковывает точки в десятичное число (младший разряд = точка 1)
и шлёт его строкой; python-сторона реверсирует строку и превращает
её в pin через pattern_to_pin. Тесты ниже проверяют этот контур целиком.
"""

import pytest

from recognition import pattern_to_pin, recognize, recognize_pattern
from recognition.braille_table import all_pins
from recognition.recognizer import binary_to_pin


class TestPatternToPin:
    def test_single_dot(self):
        assert pattern_to_pin("1") == 1          # точка 1
        assert pattern_to_pin("01") == 10        # точка 2

    def test_two_dots(self):
        assert pattern_to_pin("11") == 11        # точки 1, 2

    def test_docstring_example(self):
        # '100010' → точки 1 и 5 → 1 + 10000 = 10001 → 'Е'
        assert pattern_to_pin("100010") == 10001

    def test_empty_pattern_is_space(self):
        assert pattern_to_pin("") == 0

    def test_only_first_six_bits_counted(self):
        assert pattern_to_pin("1111111") == 111111   # 7-я точка игнорируется

    def test_binary_to_pin_is_alias(self):
        assert binary_to_pin("100010") == pattern_to_pin("100010")


class TestRoundTrip:
    """Представления pin-кода.

    pin — сумма степеней 10 (точка i → 10^(i-1)), поэтому его десятичная
    запись читается как точки 6→1 слева направо. Паттерн же — точки 1→6
    слева направо. Значит канонический паттерн pin — это его десятичная
    запись, дополненная нулями до 6 знаков и реверсированная.
    """

    @pytest.mark.parametrize("pin", all_pins())
    def test_canonical_pattern_roundtrip(self, pin: int):
        pattern = str(pin).zfill(6)[::-1]     # точки 1..6 слева направо
        assert pattern_to_pin(pattern) == pin

    @pytest.mark.parametrize("pin", all_pins())
    def test_arduino_reversal_roundtrip(self, pin: int):
        # Arduino шлёт str(pin) (ведущие нули теряются), python
        # реверсирует строку — pin обязан восстановиться в точности
        assert pattern_to_pin(str(pin)[::-1]) == pin


class TestRecognize:
    def test_pattern_to_letter_A(self):
        assert recognize_pattern("1") == "А"

    def test_pattern_to_letter_G(self):
        # точки 1, 2, 4, 5 → 11011 → 'Г'
        assert recognize_pattern("11011") == "Г"

    def test_recognize_by_pin(self):
        assert recognize(10101) == "О"

    def test_unknown_pattern(self):
        # паттерн читается слева направо как точки 1..6:
        # '000001' — активна только точка 6, такой буквы нет
        assert recognize_pattern("000001") == "?"
