"""
Экран «Математика» (gui/pages/math.py): свободный набор цифр и знаков
в математическом режиме. Проверяются: добавление символов (все 4 способа
ввода), озвучка каждого символа и числа целиком (заглушка TTS),
служебные клавиши как в буквах (Esc/Backspace/+ /Enter/«.»/«−»), пустой
набор — подсказка «Наберите точки», не-буква мат-режима — озвученная
ошибка + сброс (П-24), poll матрицы герконов. Headless (offscreen),
звук заглушён.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QPushButton

import gui.pages.math as math_mod

KP = Qt.KeyboardModifier.KeypadModifier
NO = Qt.KeyboardModifier.NoModifier


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def press(page, key, text, mod=KP):
    page.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, key, mod, text)
    )


@pytest.fixture
def page(qapp, monkeypatch):
    # Заглушки звука и TTS (паттерн tests/test_trainer_keys.py)
    monkeypatch.setattr("audio.play_sound", lambda ref: None)
    monkeypatch.setattr(math_mod, "play_sound", lambda ref: None)
    monkeypatch.setattr("speech.tts.TTSWorker.say",
                        lambda self, text: None)

    p = math_mod.MathPage(navigate=lambda *a, **k: None)
    yield p

    from core.session import session
    session.input_mode = "normal"


def type_digit_2(page):
    # цифра 2 = точки 1+2 → kp_7 + kp_4 (обычная numpad-раскладка)
    press(page, Qt.Key.Key_7, "7")
    press(page, Qt.Key.Key_4, "4")


class TestAddSymbol:
    def test_digit_added_and_voiced(self, page, monkeypatch):
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        type_digit_2(page)
        press(page, Qt.Key.Key_Plus, "+")
        assert page.text() == "2"
        assert spoken == ["два"]
        # Д-19-паттерн: точки гаснут, pin сбрасывается после добавления
        assert page.input.pin == 0
        assert not any(page.dots.active_pins())

    def test_number_sign_voiced(self, page, monkeypatch):
        # цифровой знак = точки 3456 → kp_1 + kp_8 + kp_5 + kp_2
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        for key, text in [(Qt.Key.Key_1, "1"), (Qt.Key.Key_8, "8"),
                          (Qt.Key.Key_5, "5"), (Qt.Key.Key_2, "2")]:
            press(page, key, text)
        press(page, Qt.Key.Key_Plus, "+")
        assert page.text() == "⠼"
        assert spoken == ["цифровой знак"]

    def test_sign_plus_added(self, page, monkeypatch):
        # «+» = точки 2,3,5 → kp_4 + kp_1 + kp_5
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        for key, text in [(Qt.Key.Key_4, "4"), (Qt.Key.Key_1, "1"),
                          (Qt.Key.Key_5, "5")]:
            press(page, key, text)
        press(page, Qt.Key.Key_Plus, "+")
        assert page.text() == "+"
        assert spoken == ["плюс"]

    def test_several_symbols_build_string(self, page, monkeypatch):
        monkeypatch.setattr(page.tts, "say", lambda text: None)
        type_digit_2(page)                     # 2
        press(page, Qt.Key.Key_Plus, "+")
        for key, text in [(Qt.Key.Key_7, "7"), (Qt.Key.Key_5, "5")]:
            press(page, key, text)              # точки 1+5 = 5
        press(page, Qt.Key.Key_Plus, "+")
        assert page.text() == "25"

    def test_empty_pin_hint_nothing_added(self, page, monkeypatch):
        # пустой набор при «добавить» — не пробел (решение этапа 0):
        # озвученная подсказка, символ не добавлен
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        press(page, Qt.Key.Key_Plus, "+")
        assert spoken == ["Наберите точки"]
        assert page.text() == ""
        assert page.symbols == []

    def test_invalid_pin_error_sound_speech_reset(self, page, monkeypatch):
        # не-буква мат-режима: точки 1+3 = «К» в буквенном режиме, в мат —
        # ошибка: звук + «Неправильно набрана буква» + сброс точек (П-24)
        from recognition import BRAILLE_TABLE
        assert BRAILLE_TABLE[101] == "К"      # контекст конфликта режимов

        played, spoken = [], []
        monkeypatch.setattr(math_mod, "play_sound",
                            lambda ref: played.append(ref.path))
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        press(page, Qt.Key.Key_7, "7")       # точка 1
        press(page, Qt.Key.Key_1, "1")        # точка 3
        assert page.input.pin == 101
        press(page, Qt.Key.Key_Plus, "+")
        assert page.text() == "", "не-буква не попадает в набор"
        assert page.input.pin == 0
        assert not any(page.dots.active_pins())
        assert len(played) == 1 and "неправильно" in played[0].lower()
        assert spoken == ["Неправильно набрана буква"]


class TestSpeakTyped:
    def test_period_reads_number_whole(self, page, monkeypatch):
        # «12» читается числом целиком: TTS получает «12» (SAPI —
        # «двенадцать»), а не «один два»
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        press(page, Qt.Key.Key_7, "7"); press(page, Qt.Key.Key_Plus, "+")
        type_digit_2(page);                 press(page, Qt.Key.Key_Plus, "+")
        press(page, Qt.Key.Key_Period, ".")
        assert spoken == ["один", "два", "12"]

    def test_period_reads_signs_by_word(self, page, monkeypatch):
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        type_digit_2(page); press(page, Qt.Key.Key_Plus, "+")   # 2
        for key, text in [(Qt.Key.Key_4, "4"), (Qt.Key.Key_1, "1"),
                          (Qt.Key.Key_5, "5")]:                 # +
            press(page, key, text)
        press(page, Qt.Key.Key_Plus, "+")
        press(page, Qt.Key.Key_Period, ".")
        assert spoken == ["два", "плюс", "2 плюс"]

    def test_period_empty_typed(self, page, monkeypatch):
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        press(page, Qt.Key.Key_Period, ".")
        assert spoken == ["Набор пустой"]

    def test_period_russian_locale_comma(self, page, monkeypatch):
        # Д-21: Numpad «.» на русской локали приходит как Key_Comma+KP
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        type_digit_2(page)
        press(page, Qt.Key.Key_Plus, "+")
        press(page, Qt.Key.Key_Comma, ",")
        assert spoken[-1] == "2"


class TestEditKeys:
    def test_backspace_pops_last(self, page, monkeypatch):
        monkeypatch.setattr(page.tts, "say", lambda text: None)
        type_digit_2(page); press(page, Qt.Key.Key_Plus, "+")
        press(page, Qt.Key.Key_Backspace, "")
        assert page.text() == ""
        assert page.symbols == []

    def test_backspace_keeps_current_dots(self, page, monkeypatch):
        # Backspace удаляет последний символ и не трогает текущий набор
        # точек — как в буквах
        monkeypatch.setattr(page.tts, "say", lambda text: None)
        type_digit_2(page); press(page, Qt.Key.Key_Plus, "+")
        press(page, Qt.Key.Key_7, "7")     # начали новый набор
        press(page, Qt.Key.Key_Backspace, "")
        assert page.text() == ""
        assert page.input.pin == 1 and any(page.dots.active_pins())

    def test_escape_resets_dots_keeps_typed(self, page, monkeypatch):
        monkeypatch.setattr(page.tts, "say", lambda text: None)
        type_digit_2(page); press(page, Qt.Key.Key_Plus, "+")
        press(page, Qt.Key.Key_7, "7")
        press(page, Qt.Key.Key_Escape, "")
        assert page.text() == "2"
        assert page.input.pin == 0
        assert not any(page.dots.active_pins())

    def test_kp_0_clears_all_with_announce(self, page, monkeypatch):
        # Numpad 0 — очистить (как в свободном наборе букв); действие
        # озвучено: молчаливая очистка для незрячего — как потеря
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        type_digit_2(page); press(page, Qt.Key.Key_Plus, "+")
        press(page, Qt.Key.Key_0, "0")
        assert page.text() == ""
        assert page.input.pin == 0
        assert not any(page.dots.active_pins())
        assert spoken[-1] == "Набор очищен"

    def test_kp_minus_does_nothing(self, page, monkeypatch):
        # «−» в свободном мат-наборе ничего не делает (как в буквах, Д-21;
        # отправка ответа появится в режиме заданий этапа 3)
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        type_digit_2(page); press(page, Qt.Key.Key_Plus, "+")
        press(page, Qt.Key.Key_Minus, "-")
        assert page.text() == "2"
        assert spoken == ["два"]

    def test_hint_has_no_send_word(self, page):
        # подсказка экрана не упоминает «отправить» — отправлять нечего
        assert "отправить" not in page.hint_label.text()


class TestLayouts:
    """Все 3 клавиатурные раскладки дают корректный pin → символ."""

    def test_inverted_layout_digit(self, page, monkeypatch):
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        page.modes.set_by_name("inverted")
        press(page, Qt.Key.Key_8, "8")     # точка 1
        press(page, Qt.Key.Key_5, "5")     # точка 2
        press(page, Qt.Key.Key_Plus, "+")
        assert page.text() == "2"

    def test_horizontal_layout_full_cycle(self, page, monkeypatch):
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        page.modes.set_by_name("horizontal")
        press(page, Qt.Key.Key_S, "s", NO)   # точка 1
        press(page, Qt.Key.Key_D, "d", NO)   # точка 2
        press(page, Qt.Key.Key_G, "g", NO)   # превью символа
        assert spoken == ["два"]
        press(page, Qt.Key.Key_Return, "\r", NO)
        assert page.text() == "2"
        assert not any(page.dots.active_pins())
        press(page, Qt.Key.Key_H, "h", NO)   # прослушать набранное
        # g-превью, озвучка добавленного, чтение набранного числом
        assert spoken == ["два", "два", "2"]

    def test_dots_work_with_numlock_off(self, page, monkeypatch):
        # Д-21: при выключенном NumLock точки 1+2 приходят как Home+KP
        # и Left+KP — набор и добавление работают как обычно
        monkeypatch.setattr(page.tts, "say", lambda text: None)
        press(page, Qt.Key.Key_Home, "")
        press(page, Qt.Key.Key_Left, "")
        assert page.input.pin == 11
        press(page, Qt.Key.Key_Plus, "+")
        assert page.text() == "2"

    def test_tab_switches_layout_and_resets(self, page, monkeypatch):
        monkeypatch.setattr(page.tts, "say", lambda text: None)
        press(page, Qt.Key.Key_7, "7")           # набрана точка
        press(page, Qt.Key.Key_Tab, "")
        assert page.modes.name == "inverted"
        assert page.input.pin == 0
        assert not any(page.dots.active_pins())


class TestPreview:
    def test_preview_voices_symbol(self, page, monkeypatch):
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        type_digit_2(page)
        press(page, Qt.Key.Key_Return, "\r")      # Numpad Enter — превью
        assert spoken == ["два"]
        # превью не сбрасывает набор (как в буквах)
        assert page.input.pin == 11 and any(page.dots.active_pins())

    def test_preview_empty_dots(self, page, monkeypatch):
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        press(page, Qt.Key.Key_Return, "\r")
        assert spoken == ["Точки не выбраны"]

    def test_preview_unknown_combination(self, page, monkeypatch):
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        press(page, Qt.Key.Key_7, "7")       # точка 1
        press(page, Qt.Key.Key_1, "1")       # точка 3 → вне мат-таблицы
        press(page, Qt.Key.Key_Return, "\r")
        assert spoken == ["Неизвестная комбинация"]


class _FakeReader:
    """Двойник ArduinoReader: очередь результатов read(), флаг close()."""

    def __init__(self, results):
        self.connected = True
        self._results = list(results)
        self.closed = False

    def read(self):
        if self._results:
            return self._results.pop(0)
        return None

    def close(self):
        self.closed = True


class TestMatrixPoll:
    """Матрица герконов в мат-режиме: событие → общий путь pin."""

    def test_valid_pin_added_and_mirrored(self, page, monkeypatch):
        # точки 1+5 = цифра 5: символ добавлен, озвучен, подсветка —
        # зеркало железа (магниты ещё поднесены, не гаснет)
        spoken = []
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        page.reader = _FakeReader([(10001, "Е")])
        page._poll()
        assert page.text() == "5"
        assert spoken == ["пять"]
        assert page.dots.active_pins() == \
            [True, False, False, False, True, False]

    def test_invalid_pin_error_and_dots_reset(self, page, monkeypatch):
        played, spoken = [], []
        monkeypatch.setattr(math_mod, "play_sound",
                            lambda ref: played.append(ref.path))
        monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
        page.reader = _FakeReader([(101, "?")])   # точки 1+3 — не-буква
        page._poll()
        assert page.text() == ""
        assert len(played) == 1 and "неправильно" in played[0].lower()
        assert spoken == ["Неправильно набрана буква"]
        assert not any(page.dots.active_pins())

    def test_disconnected_shows_status(self, page):
        page.reader = None
        page._poll()
        assert page.status_label.text() == \
            "Матрица отключена — проверьте USB-кабель"

    def test_hide_closes_reader(self, page):
        from PySide6.QtGui import QHideEvent
        page.reader = _FakeReader([])
        page.hideEvent(QHideEvent())
        assert page.reader is None
        assert not page.poll_timer.isActive()


class TestMainWindowNavigation:
    """Навигация на экран «Математика» и обратно (ТЗ §5.6)."""

    def test_navigate_math_and_back(self, qapp):
        from gui.main_window import MainWindow
        w = MainWindow(mode="menu")
        w.navigate("math")
        assert w.stack.currentWidget() is w.math_page
        w.navigate("menu")
        assert w.stack.currentWidget() is w.menu_page

    def test_back_button_returns_to_menu(self, qapp):
        from gui.main_window import MainWindow
        w = MainWindow(mode="menu")
        w.navigate("math")
        back = w.math_page.findChild(QPushButton, "backButton")
        assert back is not None
        back.click()
        assert w.stack.currentWidget() is w.menu_page

    def test_result_label_accessible(self, qapp):
        # доступность: экранный вывод набранного имеет имя для NVDA
        from gui.main_window import MainWindow
        w = MainWindow(mode="menu")
        assert w.math_page.result_label.accessibleName() == "Набранное число"
