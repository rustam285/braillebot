"""
gui/keys.py

Преобразование клавиш Qt в нейтральные имена input_modes
("kp_7", "s", "kp_enter", "tab", …).

В Qt numpad-клавиши не имеют собственных кодов: цифра 7 на numpad —
это Key_7 с модификатором KeypadModifier (при включённом NumLock).

При ВЫКЛЮЧЕННОМ NumLock цифры numpad приходят кодами навигации
(End/Down/Left/…), но тоже с KeypadModifier — а основная навигационная
группа клавиатуры (главные End/Delete/стрелки) приходит без него.
Поэтому брайлевские точки работают при любом положении NumLock (Д-21;
поведение проверено на Windows синтезом аппаратных скан-кодов).

Numpad «.» зависит ещё и от локали: на русской Windows VK_DECIMAL
приходит как Key_Comma (десятичный разделитель — запятая), на локали
с точкой — как Key_Period. Оба распознаются как kp_period (Д-21).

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

# Numpad при выключенном NumLock: навигационные коды цифр/точки.
# Физическое соответствие: Home=7  Up=8  PgUp=9 / Left=4  Clear=5  Right=6 /
# End=1  Down=2  PgDn=3 / Insert=0  Delete=«.»
_NUMLOCK_OFF_NUMPAD = {
    Qt.Key.Key_Home:     "kp_7",
    Qt.Key.Key_Up:       "kp_8",
    Qt.Key.Key_PageUp:   "kp_9",
    Qt.Key.Key_Left:     "kp_4",
    Qt.Key.Key_Clear:    "kp_5",
    Qt.Key.Key_Right:    "kp_6",
    Qt.Key.Key_End:      "kp_1",
    Qt.Key.Key_Down:     "kp_2",
    Qt.Key.Key_PageDown: "kp_3",
    Qt.Key.Key_Insert:   "kp_0",
    Qt.Key.Key_Delete:   "kp_period",
}

_DIGITS = {getattr(Qt.Key, f"Key_{d}"): str(d) for d in range(10)}


def neutral_name(event: QKeyEvent) -> str:
    """Возвращает нейтральное имя нажатой клавиши."""
    key = event.key()
    is_keypad = bool(
        event.modifiers() & Qt.KeyboardModifier.KeypadModifier
    )

    # Цифры numpad при выключенном NumLock (Д-21)
    if is_keypad:
        nav = _NUMLOCK_OFF_NUMPAD.get(key)
        if nav is not None:
            return nav

    # Numpad «.» на русской локали Windows приходит как Key_Comma:
    # VK_DECIMAL отображается в десятичный разделитель локали (запятая),
    # Qt передаёт это кодом запятой; на точечной локали — Key_Period.
    # Оба случая — это «прослушать слово» (Д-21)
    if is_keypad and key in (Qt.Key.Key_Period, Qt.Key.Key_Comma):
        return "kp_period"

    if key in _DIGITS:
        digit = _DIGITS[key]
        if is_keypad:
            return f"kp_{digit}"
        return digit

    base = _SPECIAL.get(key)
    if base is not None:
        if base in _KEYPAD_ALSO and is_keypad:
            return f"kp_{base}"
        return base

    if Qt.Key.Key_A <= key <= Qt.Key.Key_Z:
        return chr(ord("a") + key - Qt.Key.Key_A)

    return f"key_{key}"
