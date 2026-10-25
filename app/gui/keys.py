"""
gui/keys.py

Преобразование клавиш Qt в нейтральные имена input_modes
("kp_7", "s", "kp_enter", "tab", …).

В Qt numpad-клавиши не имеют собственных кодов: цифра 7 на numpad —
это Key_7 с модификатором KeypadModifier (при включённом NumLock).
Брайлевский ввод по-прежнему требует NumLock ON — как и в pygame.

Аппаратные коды не зависят от раскладки (русская/английская):
клавиша S всегда Key_S.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent

_SPECIAL = {
    Qt.Key.Key_Enter:     "enter",
    Qt.Key.Key_Return:    "enter",
    Qt.Key.Key_Tab:       "tab",
    Qt.Key.Key_Space:     "space",
    Qt.Key.Key_Escape:    "escape",
    Qt.Key.Key_Backspace: "backspace",
    Qt.Key.Key_Delete:    "delete",
    Qt.Key.Key_F5:        "f5",
    Qt.Key.Key_Plus:      "plus",
    Qt.Key.Key_Minus:     "minus",
    Qt.Key.Key_Period:    "period",
}

# Клавиши, различающиеся по расположению (numpad / основной ряд)
_KEYPAD_ALSO = {"plus", "minus", "period", "enter"}

_DIGITS = {getattr(Qt.Key, f"Key_{d}"): str(d) for d in range(10)}


def neutral_name(event: QKeyEvent) -> str:
    """Возвращает нейтральное имя нажатой клавиши."""
    key = event.key()

    if key in _DIGITS:
        digit = _DIGITS[key]
        if event.modifiers() & Qt.KeyboardModifier.KeypadModifier:
            return f"kp_{digit}"
        return digit

    base = _SPECIAL.get(key)
    if base is not None:
        if base in _KEYPAD_ALSO and \
           event.modifiers() & Qt.KeyboardModifier.KeypadModifier:
            return f"kp_{base}"
        return base

    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        return chr(ord("a") + key - Qt.Key.Key_A)

    return f"key_{key}"
