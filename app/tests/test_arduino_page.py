"""
Экран «Матрица герконов» (gui/pages/arduino.py) — регрессия находки
этапа 0 (ТЗ Этапа 1 §5.7): при не-букве (комбинация вне таблицы
Брайля) метка раньше молча гасла — для незрячего тихий отказ
неотличим от зависания. Общее поведение (П-24): звук «неправильно» +
фраза «Неправильно набрана буква» + сброс подсветки. Экран остаётся
буквенным. Headless (offscreen), звук заглушён.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import gui.pages.arduino as arduino_mod


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def page(qapp, monkeypatch):
    monkeypatch.setattr("audio.play_sound", lambda ref: None)
    monkeypatch.setattr(arduino_mod, "play_sound", lambda ref: None)
    monkeypatch.setattr("speech.tts.TTSWorker.say",
                        lambda self, text: None)

    p = arduino_mod.ArduinoPage(navigate=lambda *a, **k: None)
    yield p


class _FakeReader:
    """Двойник ArduinoReader: фиксированный результат одного read()."""

    def __init__(self, result):
        self.connected = True
        self._result = result

    def read(self):
        result, self._result = self._result, None
        return result

    def close(self):
        pass


def _poll_with(page, result):
    page.reader = _FakeReader(result)
    page._poll()


class TestNonLetterAnnounced:
    def test_non_letter_plays_error_and_speaks(self, page, monkeypatch):
        played, spoken = [], []
        monkeypatch.setattr(arduino_mod, "play_sound",
                            lambda ref: played.append(ref.path))
        monkeypatch.setattr(page.tts, "say",
                            lambda text: spoken.append(text))

        # точки 3+6 (pin 100100) — буквы нет: раньше метка молча гасла
        _poll_with(page, (100100, "?"))

        assert page.letter_label.text() == ""
        assert len(played) == 1 and "неправильно" in played[0].lower()
        assert spoken == ["Неправильно набрана буква"]

    def test_non_letter_resets_dots(self, page, monkeypatch):
        monkeypatch.setattr(page.tts, "say", lambda text: None)
        _poll_with(page, (100100, "?"))
        assert not any(page.dots.active_pins()), \
            "отвергнутый набор не должен оставаться подсвеченным"


class TestValidLetterUnchanged:
    def test_letter_plays_sound_and_shows(self, page, monkeypatch):
        # валидная буква: прежнее поведение — .ogg буквы + метка
        from resources import letters
        played, spoken = [], []
        monkeypatch.setattr(arduino_mod, "play_sound",
                            lambda ref: played.append(ref))
        monkeypatch.setattr(page.tts, "say",
                            lambda text: spoken.append(text))

        _poll_with(page, (11, "Б"))

        assert page.letter_label.text() == "Буква Б"
        assert played == [letters[11].sound]
        assert spoken == [], "корректная буква — без фразы об ошибке"

    def test_letter_keeps_dots_mirror(self, page, monkeypatch):
        # подсветка — зеркало железа: при валидной букве не гаснет
        monkeypatch.setattr(page.tts, "say", lambda text: None)
        _poll_with(page, (11, "Б"))
        assert any(page.dots.active_pins())

    def test_yo_letter_shows_and_plays(self, page, monkeypatch):
        # буква Ё (pin 100001, точки 1+6) доступна и через матрицу
        # герконов — ТЗ Этапа 2 §2.2 («доступна во всех режимах»)
        from resources import letters
        played = []
        monkeypatch.setattr(arduino_mod, "play_sound",
                            lambda ref: played.append(ref))
        monkeypatch.setattr(page.tts, "say", lambda text: None)

        _poll_with(page, (100001, "Ё"))

        assert page.letter_label.text() == "Буква Ё"
        assert played == [letters[100001].sound]
