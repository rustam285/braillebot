"""
recognition/recognizer.py

Бинаризация паттерна от Arduino и сопоставление с таблицей.
Используется из input_modes/arduino_input.py.
"""

from .braille_table import pin_to_char, is_valid, BRAILLE_TABLE


def pattern_to_pin(pattern: str) -> int:
    """
    Преобразует строку-паттерн от Arduino ('100010') в pin-код.
    Arduino шлёт биты точек 1-6 слева направо.
    Возвращает int — сумму степеней 10 для активных точек.
    """
    pin        = 0
    multiplier = 1
    for bit in pattern[:6]:          # не больше 6 точек
        if bit == '1':
            pin += multiplier
        multiplier *= 10
    return pin


def binary_to_pin(binary_str: str) -> int:
    """
    Альтернативный вход: строка уже в нужном порядке точек.
    Например, '100010' → точки 1 и 5 → pin = 1 + 10000 = 10001 → 'Е'
    """
    return pattern_to_pin(binary_str)


def recognize(pin: int) -> str:
    """pin → буква. Возвращает '?' если неизвестно."""
    return pin_to_char(pin)


def recognize_pattern(pattern: str) -> str:
    """Строка паттерна → буква. Удобная обёртка для arduino_input."""
    return recognize(pattern_to_pin(pattern))