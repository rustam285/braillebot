"""
Тесты маппинга Qt-клавиш на нейтральные имена (gui/keys.py).

Numpad-клавиши в Qt различаются модификатором KeypadModifier
(при включённом NumLock) — ровно это проверяем. Запуск headless
(offscreen), GUI-окна не создаются.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from gui.keys import neutral_name

KP = Qt.KeyboardModifier.KeypadModifier
NO = Qt.KeyboardModifier.NoModifier

CASES = [
    # (key, modifiers, text, expected)
    (Qt.Key.Key_7,          KP, "7",  "kp_7"),
    (Qt.Key.Key_4,          KP, "4",  "kp_4"),
    (Qt.Key.Key_1,          KP, "1",  "kp_1"),
    (Qt.Key.Key_8,          KP, "8",  "kp_8"),
    (Qt.Key.Key_5,          KP, "5",  "kp_5"),
    (Qt.Key.Key_2,          KP, "2",  "kp_2"),
    (Qt.Key.Key_7,          NO, "7",  "7"),
    (Qt.Key.Key_Plus,       KP, "+",  "kp_plus"),
    (Qt.Key.Key_Minus,      KP, "-",  "kp_minus"),
    (Qt.Key.Key_Period,     KP, ".",  "kp_period"),
    (Qt.Key.Key_Return,     KP, "\r", "kp_enter"),
    (Qt.Key.Key_Return,     NO, "\r", "enter"),
    (Qt.Key.Key_Enter,      NO, "\r", "enter"),
    (Qt.Key.Key_S,          NO, "s",  "s"),
    (Qt.Key.Key_D,          NO, "d",  "d"),
    (Qt.Key.Key_F,          NO, "f",  "f"),
    (Qt.Key.Key_J,          NO, "j",  "j"),
    (Qt.Key.Key_K,          NO, "k",  "k"),
    (Qt.Key.Key_L,          NO, "l",  "l"),
    (Qt.Key.Key_G,          NO, "g",  "g"),
    (Qt.Key.Key_H,          NO, "h",  "h"),
    (Qt.Key.Key_Tab,        NO, "",   "tab"),
    (Qt.Key.Key_Space,      NO, " ",  "space"),
    (Qt.Key.Key_Escape,     NO, "",   "escape"),
    (Qt.Key.Key_Backspace,  NO, "",   "backspace"),
    # Д-21: цифры numpad при выключенном NumLock приходят кодами
    # навигации с KeypadModifier → должны распознаваться как kp_*
    # (физическое соответствие: End=1  Down=2  PgDn=3 / Left=4  Clear=5
    #  Right=6 / Home=7  Up=8  PgUp=9 / Insert=0  Delete=«.»)
    (Qt.Key.Key_End,        KP, "",   "kp_1"),
    (Qt.Key.Key_Down,       KP, "",   "kp_2"),
    (Qt.Key.Key_PageDown,   KP, "",   "kp_3"),
    (Qt.Key.Key_Left,       KP, "",   "kp_4"),
    (Qt.Key.Key_Clear,      KP, "",   "kp_5"),
    (Qt.Key.Key_Right,      KP, "",   "kp_6"),
    (Qt.Key.Key_Home,       KP, "",   "kp_7"),
    (Qt.Key.Key_Up,         KP, "",   "kp_8"),
    (Qt.Key.Key_PageUp,     KP, "",   "kp_9"),
    (Qt.Key.Key_Insert,     KP, "",   "kp_0"),
    (Qt.Key.Key_Delete,     KP, "\x7f", "kp_period"),
    # Д-21: Numpad «.» на русской локали Windows — VK_DECIMAL → Key_Comma
    # (десятичный разделитель-запятая), на точечной локали — Key_Period
    (Qt.Key.Key_Comma,      KP, ",",  "kp_period"),
    (Qt.Key.Key_Comma,      NO, ",",  "key_44"),   # запятая главного ряда
]


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.mark.parametrize("key,mods,text,expected", CASES)
def test_neutral_name(qapp, key, mods, text, expected):
    ev = QKeyEvent(QEvent.Type.KeyPress, key, mods, text)
    assert neutral_name(ev) == expected


def test_braille_letter_B_via_numpad(qapp):
    """Буква Б = точки 1+2 = kp_7 + kp_4 → pin 11 (сквозной сценарий)."""
    from input_modes import InputHandler
    from input_modes.normal import NormalMode

    handler = InputHandler()
    km = NormalMode().get_map()
    for key in (Qt.Key.Key_7, Qt.Key.Key_4):
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, "7")
        handler.press(neutral_name(ev), km)
    assert handler.pin == 11


def test_braille_letter_B_numlock_off(qapp):
    """Д-21: та же буква Б при выключенном NumLock — точки 1+2 приходят
    как Home+KP и Left+KP, распознаются и дают тот же pin."""
    from input_modes import InputHandler
    from input_modes.normal import NormalMode

    handler = InputHandler()
    km = NormalMode().get_map()
    for key in (Qt.Key.Key_Home, Qt.Key.Key_Left):
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, "")
        handler.press(neutral_name(ev), km)
    assert handler.pin == 11


def test_main_navigation_cluster_is_not_numpad(qapp):
    """Д-21, контроль: главные навигационные клавиши (End/Delete/стрелки)
    приходят БЕЗ KeypadModifier и не должны превращаться в kp_*-точки."""
    for key in (Qt.Key.Key_End, Qt.Key.Key_Down, Qt.Key.Key_Home,
                Qt.Key.Key_Left, Qt.Key.Key_Delete, Qt.Key.Key_Insert,
                Qt.Key.Key_Up, Qt.Key.Key_Right,
                Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
        ev = QKeyEvent(QEvent.Type.KeyPress, key, NO, "")
        assert not neutral_name(ev).startswith("kp_"), key
