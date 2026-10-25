"""
Тесты раскладок ввода (input_modes/).

Проверяют нейтральные имена клавиш (после отвязки от pygame),
корректность pin-сумм каждой раскладки и защиту от автоповтора.
"""

import pytest

from input_modes.handler import InputHandler, ModeManager, _MODES
from input_modes.normal import NormalMode
from input_modes.inverted import InvertedMode
from input_modes.horizontal import HorizontalMode


class FakeTTS:
    """ModeManager озвучивает смену режима — пишем в список вместо речи."""

    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


class TestLayouts:
    def test_keys_are_neutral_strings(self):
        # ни int-кодов pygame, ни других типов — только имена
        for mode in _MODES:
            for key in mode.get_map():
                assert isinstance(key, str), (
                    f"{mode.name()}: клавиша {key!r} не строка"
                )

    def test_six_dots_each(self):
        for mode in _MODES:
            assert len(mode.get_map()) == 6
            # все шесть точек покрыты по одному разу
            idx = sorted(i for _, i in mode.get_map().values())
            assert idx == [0, 1, 2, 3, 4, 5]

    def test_full_pin_sum(self):
        # все шесть точек → pin 111111 (все единицы)
        for mode in _MODES:
            total = sum(v for v, _ in mode.get_map().values())
            assert total == 111111

    def test_normal_mapping(self):
        m = NormalMode().get_map()
        assert m["kp_7"] == (1, 0)
        assert m["kp_2"] == (100000, 5)

    def test_inverted_mirrors_normal(self):
        n, inv = NormalMode().get_map(), InvertedMode().get_map()
        for key in n:
            pin_n, idx_n = n[key]
            # в инвертированной та же точка висит на зеркальной клавише
            mirror = {"kp_7": "kp_8", "kp_4": "kp_5", "kp_1": "kp_2",
                      "kp_8": "kp_7", "kp_5": "kp_4", "kp_2": "kp_1"}[key]
            assert inv[mirror] == (pin_n, idx_n)

    def test_horizontal_home_row(self):
        m = HorizontalMode().get_map()
        assert set(m) == {"s", "d", "f", "j", "k", "l"}


class TestInputHandler:
    def test_press_accumulates_pin(self):
        h = InputHandler()
        km = NormalMode().get_map()
        assert h.press("kp_7", km) == 0      # точка 1
        assert h.press("kp_4", km) == 1      # точка 2
        assert h.pin == 11                   # буква Б

    def test_auto_repeat_ignored(self):
        h = InputHandler()
        km = NormalMode().get_map()
        h.press("kp_7", km)
        assert h.press("kp_7", km) is None   # удержание клавиши
        assert h.pin == 1

    def test_non_braille_key(self):
        h = InputHandler()
        assert h.press("x", NormalMode().get_map()) is None
        assert h.pin == 0

    def test_reset(self):
        h = InputHandler()
        km = NormalMode().get_map()
        h.press("kp_7", km)
        h.reset()
        assert h.pin == 0
        # после сброса клавишу можно нажать снова
        assert h.press("kp_7", km) == 0


class TestModeManager:
    def test_cycle_order_and_announce(self):
        tts = FakeTTS()
        m = ModeManager(tts)
        order = [m.name]
        for _ in range(3):
            m.cycle()
            order.append(m.name)
        assert order == ["normal", "inverted", "horizontal", "normal"]
        assert len(tts.said) == 3
        assert "Горизонтальный" in tts.said[1]

    def test_set_by_name(self):
        m = ModeManager(FakeTTS())
        m.set_by_name("horizontal")
        assert m.name == "horizontal"
        with pytest.raises(ValueError):
            m.set_by_name("нетакой")
