"""
Клавиатура тренажёра (keyPressEvent): регрессия Д-19 — после
добавления буквы (Numpad + или Enter в горизонтальной раскладке)
подсветка точек обязана гаснуть вместе со сбросом pin; превью по
Numpad Enter, наоборот, набор сохраняет. Headless (offscreen),
звук заглушён — ни PortAudio, ни .ogg.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

import dictation.module as module_mod
import gui.pages.trainer as trainer_mod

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
    # Заглушки звука: LetterResource.play_sound импортирует
    # play_sound из пакета audio при каждом вызове — глушим атрибут
    # пакета, а не модуля backend
    monkeypatch.setattr("audio.play_sound", lambda ref: None)
    monkeypatch.setattr(trainer_mod, "play_sound", lambda ref: None)
    monkeypatch.setattr(module_mod, "play_sound", lambda ref: None)
    # Без реального синтеза речи (ветка ошибки буквы говорит через tts)
    monkeypatch.setattr("speech.tts.TTSWorker.say",
                        lambda self, text: None)

    p = trainer_mod.TrainerPage(navigate=lambda *a, **k: None)
    p._hint_timer.stop()
    yield p

    from core.session import session
    session.mode = "free"
    session.student_id = None


class TestNumpadAddLetter:
    def test_plus_clears_dots_visuals(self, page):
        # Д-19: буква Б = точки 1+2 (kp_7 + kp_4); после Numpad +
        # точки оставались гореть при сброшенном pin
        press(page, Qt.Key.Key_7, "7")
        press(page, Qt.Key.Key_4, "4")
        assert page.input.pin == 11
        press(page, Qt.Key.Key_Plus, "+")
        assert page.word_text().upper() == "Б"
        assert page.input.pin == 0
        assert not any(page.dots.active_pins()), \
            "подсветка точек должна гаснуть после добавления буквы"

    def test_enter_preview_keeps_dots(self, page):
        # превью (прослушать букву) не сбрасывает набор: ученик
        # продолжает смотреть набранную комбинацию
        press(page, Qt.Key.Key_7, "7")
        press(page, Qt.Key.Key_4, "4")
        press(page, Qt.Key.Key_Return, "\r")
        assert page.input.pin == 11
        assert any(page.dots.active_pins())

    def test_plus_with_empty_pin_adds_space(self, page):
        # пробел в Брайле — пустая комбинация точек: Numpad + без
        # набранных точек разделяет слова (не ошибка, не пустой ввод)
        press(page, Qt.Key.Key_Plus, "+")
        assert page.word_text() == " "
        assert page.input.pin == 0

    def test_dots_work_with_numlock_off(self, page):
        # Д-21: при выключенном NumLock точки 1+2 приходят как Home+KP
        # и Left+KP — должны набираться и подсвечиваться как обычно
        press(page, Qt.Key.Key_Home, "")
        press(page, Qt.Key.Key_Left, "")
        assert page.input.pin == 11
        assert any(page.dots.active_pins())

    @pytest.mark.parametrize("dot_key, dot_text", [
        (Qt.Key.Key_Period, "."),   # локаль с точкой-разделителем
        (Qt.Key.Key_Comma, ","),    # русская локаль: VK_DECIMAL → запятая
        (Qt.Key.Key_Delete, "\x7f"),   # NumLock выключен
    ])
    def test_numpad_period_speaks_word_any_locale(
            self, page, monkeypatch, dot_key, dot_text):
        # Д-21 (сообщение пользователя): клавиша «точка» на numpad не
        # озвучивала слово — на русской локали она приходит запятой.
        # Все три варианта клавиши обязаны звать _speak_word
        spoken = []
        monkeypatch.setattr(page, "_speak_word",
                            lambda: spoken.append(page.word_text()))
        press(page, Qt.Key.Key_7, "7")
        press(page, Qt.Key.Key_4, "4")
        press(page, Qt.Key.Key_Plus, "+")
        press(page, dot_key, dot_text)
        assert spoken == ["Б"], \
            "«Numpad . — прослушать слово» должен работать в любой локали"


class TestHorizontalAddLetter:
    def test_enter_adds_letter_and_clears_dots(self, page):
        # горизонтальная «Перкинс»: S/D/F — точки 1/2/3; добавление —
        # Enter основного ряда; точки гаснут так же, как по Numpad +
        page.modes.set_by_name("horizontal")
        press(page, Qt.Key.Key_S, "s", NO)
        press(page, Qt.Key.Key_D, "d", NO)
        assert page.input.pin == 11
        press(page, Qt.Key.Key_Return, "\r", NO)
        assert page.word_text().upper() == "Б"
        assert page.input.pin == 0
        assert not any(page.dots.active_pins())


class TestYoLetterAllLayouts:
    """Буква Ё (pin 100001, точки 1+6) набирается всеми способами
    ввода — ТЗ Этапа 2 §2.2 («доступна во всех режимах»)."""

    def test_yo_numpad_layout(self, page):
        # обычная раскладка: kp_7 (точка 1) + kp_2 (точка 6)
        press(page, Qt.Key.Key_7, "7")
        press(page, Qt.Key.Key_2, "2")
        assert page.input.pin == 100001
        press(page, Qt.Key.Key_Plus, "+")
        assert page.word_text().upper() == "Ё"

    def test_yo_numpad_numlock_off(self, page):
        # Д-21: при выключенном NumLock точки 1+6 = Home+KP и Down+KP
        press(page, Qt.Key.Key_Home, "")
        press(page, Qt.Key.Key_Down, "")
        assert page.input.pin == 100001
        press(page, Qt.Key.Key_Plus, "+")
        assert page.word_text().upper() == "Ё"

    def test_yo_inverted_layout(self, page):
        # зеркальная раскладка: точка 1 — kp_8, точка 6 — kp_1
        page.modes.set_by_name("inverted")
        press(page, Qt.Key.Key_8, "8")
        press(page, Qt.Key.Key_1, "1")
        assert page.input.pin == 100001
        press(page, Qt.Key.Key_Plus, "+")
        assert page.word_text().upper() == "Ё"

    def test_yo_horizontal_layout(self, page):
        # «Перкинс»: точка 1 — S, точка 6 — L
        page.modes.set_by_name("horizontal")
        press(page, Qt.Key.Key_S, "s", NO)
        press(page, Qt.Key.Key_L, "l", NO)
        assert page.input.pin == 100001
        press(page, Qt.Key.Key_Return, "\r", NO)
        assert page.word_text().upper() == "Ё"


class TestWrongLetterCombination:
    """Не-буква при добавлении (нет комбинации в таблице Брайля):
    звук ошибки + «Неправильно набрана буква» + сброс точек —
    ученик набирает букву заново (заявка пользователя)."""

    def test_invalid_pin_error_sound_speech_and_reset(self, page, monkeypatch):
        played, spoken = [], []
        monkeypatch.setattr(trainer_mod, "play_sound",
                            lambda ref: played.append(ref.path))
        monkeypatch.setattr(page.tts, "say",
                            lambda text: spoken.append(text))

        # точки 3+6 (kp_1 + kp_2) — комбинация вне таблицы (не буква)
        press(page, Qt.Key.Key_1, "1")
        press(page, Qt.Key.Key_2, "2")
        assert page.input.pin == 100100
        press(page, Qt.Key.Key_Plus, "+")

        assert page.word_text() == "", \
            "не-буква не должна попадать в слово"
        assert page.input.pin == 0, "точки сбрасываются для нового набора"
        assert not any(page.dots.active_pins())
        assert len(played) == 1 and "неправильно" in played[0].lower()
        assert spoken == ["Неправильно набрана буква"]

    def test_valid_letter_no_error(self, page, monkeypatch):
        played, spoken = [], []
        monkeypatch.setattr(trainer_mod, "play_sound",
                            lambda ref: played.append(ref.path))
        monkeypatch.setattr(page.tts, "say",
                            lambda text: spoken.append(text))

        press(page, Qt.Key.Key_7, "7")
        press(page, Qt.Key.Key_4, "4")
        press(page, Qt.Key.Key_Plus, "+")

        assert page.word_text().upper() == "Б"
        assert spoken == [], "корректная буква — без ошибки"
        # звук буквы идёт через LetterResource (заглушён пакетно);
        # через системный play_sound не должно быть ни одного вызова
        assert played == []

    def test_empty_pin_still_space_not_error(self, page, monkeypatch):
        # Numpad + без точек — пробел (Д-19), это не ошибка
        spoken = []
        monkeypatch.setattr(page.tts, "say",
                            lambda text: spoken.append(text))
        press(page, Qt.Key.Key_Plus, "+")
        assert page.word_text() == " "
        assert spoken == []

    def test_horizontal_enter_invalid_pin(self, page, monkeypatch):
        # в «Перкинсе» та же ошибка по Enter: точки f(3)+l(6) — не буква
        spoken = []
        monkeypatch.setattr(page.tts, "say",
                            lambda text: spoken.append(text))
        page.modes.set_by_name("horizontal")
        press(page, Qt.Key.Key_F, "f", NO)
        press(page, Qt.Key.Key_L, "l", NO)
        assert page.input.pin == 100100
        press(page, Qt.Key.Key_Return, "\r", NO)
        assert page.word_text() == ""
        assert page.input.pin == 0
        assert spoken == ["Неправильно набрана буква"]


class TestSubmitWord:
    """Д-21: «Отправить слово» (Numpad −) — только в режиме диктанта."""

    def test_free_mode_minus_is_ignored(self, page):
        # в свободном наборе слово не «отправляется»: остаётся на экране
        # (прослушать его по-прежнему можно через Numpad . )
        press(page, Qt.Key.Key_7, "7")
        press(page, Qt.Key.Key_4, "4")
        press(page, Qt.Key.Key_Plus, "+")
        assert page.word_text().upper() == "Б"
        press(page, Qt.Key.Key_Minus, "-")
        assert page.word_text().upper() == "Б", \
            "в свободном режиме Numpad − ничего не должен делать"

    def test_dictation_minus_sends_word(self, page):
        from core.session import session

        session.mode = "dictation"
        checked = []

        class _Module:
            def check_word(self, word):
                checked.append(word)

        page.dictation_module = _Module()
        try:
            press(page, Qt.Key.Key_7, "7")
            press(page, Qt.Key.Key_4, "4")
            press(page, Qt.Key.Key_Plus, "+")
            press(page, Qt.Key.Key_Minus, "-")
            assert checked == ["б"], \
                "в диктанте слово уходит на проверку (в нижнем регистре)"
            assert page.word_text() == "", \
                "после отправки экран слова очищается"
        finally:
            page.dictation_module = None
            session.mode = "free"

    def test_hint_mentions_submit_only_in_dictation(self, page):
        # подсказка на экране: «отправить слово» упоминается только
        # в диктанте (Д-21), в свободном наборе — нет
        from core.session import session

        session.mode = "free"
        page._update_hint()
        assert "отправить слово" not in page.hint_label.text()

        session.mode = "dictation"
        page._update_hint()
        assert "отправить слово" in page.hint_label.text()

        session.mode = "free"
        page._update_hint()


class TestPeriodInDictation:
    """Этап 2, ТЗ §1: «.» в диктанте повторяет озвучку диктуемого слова
    (без списания попытки), в свободном наборе читает набранное."""

    def test_free_mode_period_reads_typed_word(self, page, monkeypatch):
        # свободный набор: прежнее поведение (П-23)
        from core.session import session
        session.mode = "free"
        spoken = []
        monkeypatch.setattr(page, "_speak_word",
                            lambda: spoken.append("speak"))

        class _Mod:
            def repeat_word(self):
                spoken.append("repeat")

        page.dictation_module = _Mod()
        try:
            press(page, Qt.Key.Key_Period, ".")
            assert spoken == ["speak"]
        finally:
            page.dictation_module = None

    def test_dictation_period_repeats_dictated_word(self, page, monkeypatch):
        from core.session import session
        session.mode = "dictation"
        spoken = []
        monkeypatch.setattr(page, "_speak_word",
                            lambda: spoken.append("speak"))

        class _Mod:
            def repeat_word(self):
                spoken.append("repeat")

        page.dictation_module = _Mod()
        try:
            press(page, Qt.Key.Key_Period, ".")
            assert spoken == ["repeat"], \
                "в диктанте «.» повторяет диктуемое слово, а не набранное"
        finally:
            page.dictation_module = None
            session.mode = "free"

    def test_horizontal_h_repeats_in_dictation(self, page, monkeypatch):
        # «Перкинс»: та же маршрутизация через клавишу H
        from core.session import session
        session.mode = "dictation"
        spoken = []
        monkeypatch.setattr(page, "_speak_word",
                            lambda: spoken.append("speak"))

        class _Mod:
            def repeat_word(self):
                spoken.append("repeat")

        page.dictation_module = _Mod()
        try:
            page.modes.set_by_name("horizontal")
            press(page, Qt.Key.Key_H, "h", NO)
            assert spoken == ["repeat"]
        finally:
            page.dictation_module = None
            session.mode = "free"

    def test_hint_period_word_differs_by_mode(self, page):
        # подсказка: в свободном наборе «.» прослушивает набранное,
        # в диктанте — повторяет диктуемое
        from core.session import session

        session.mode = "free"
        page._update_hint()
        assert "прослушать слово" in page.hint_label.text()
        assert "повторить слово" not in page.hint_label.text()

        session.mode = "dictation"
        page._update_hint()
        assert "повторить слово" in page.hint_label.text()
        assert "прослушать слово" not in page.hint_label.text()

        session.mode = "free"
        page._update_hint()
