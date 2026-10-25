"""
Тесты адаптивного построителя слов диктанта (dictation/queue_builder.py).

queue_builder импортирует данные из пакета `dictionaries`, который при
импорте инициализирует pygame и загружает все звуки. Чтобы тесты были
легковесными и не зависели от аудиоустройства, пакет подменяется
стабом с синтетическим словарём, а queue_builder загружается напрямую
из файла (без тяжёлого dictation/__init__.py).
"""

import importlib.util
import random
import sys
import types
from collections import OrderedDict
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parent.parent
MODULE_PATH = APP_ROOT / "dictation" / "queue_builder.py"

# Синтетический словарь:
#   «Начальный диктант» — ровно 10 слов (полный диктант без добора)
#   «У» — 3 слова (нужно добрать 7 из начального)
#   «Р» — 4 слова (добор из начального и «У»)
STUB_DICTATIONS = OrderedDict([
    ("Начальный диктант", [f"нач{i}" for i in range(10)]),
    ("У", ["лук", "лапа", "лупа"]),
    ("Р", ["рот", "рука", "рама", "роза"]),
])
STUB_LETTERS = list(STUB_DICTATIONS.keys())


@pytest.fixture(scope="module")
def qb():
    """Загружает queue_builder с подменённым пакетом dictionaries."""
    stub = types.ModuleType("dictionaries")
    stub.dictations = STUB_DICTATIONS
    stub.letters_for_dictations = STUB_LETTERS
    sys.modules["dictionaries"] = stub
    try:
        spec = importlib.util.spec_from_file_location(
            "queue_builder_under_test", MODULE_PATH
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.modules.pop("dictionaries", None)


class TestInitialDictation:
    def test_returns_first_ten_words_unchanged(self, qb):
        history: list = []
        words = qb.build_word_list("Начальный диктант", history)
        assert words == [f"нач{i}" for i in range(10)]

    def test_history_filled(self, qb):
        history: list = []
        qb.build_word_list("Начальный диктант", history)
        assert f"нач0" in history and f"нач9" in history


class TestAdaptivePadding:
    def test_short_dictation_padded_to_ten(self, qb):
        random.seed(42)
        words = qb.build_word_list("У", [])
        assert len(words) == 10

    def test_main_words_come_first(self, qb):
        random.seed(42)
        words = qb.build_word_list("У", [])
        assert words[:3] == ["лук", "лапа", "лупа"]

    def test_padding_from_previous_only(self, qb):
        random.seed(42)
        words = qb.build_word_list("У", [])
        previous = set(STUB_DICTATIONS["Начальный диктант"])
        for w in words[3:]:
            assert w in previous, f"слово {w!r} не из ранее изученных"

    def test_padding_uses_all_previous_letters(self, qb):
        # после прохождения «Начального» и «У» диктант «Р» добирает
        # словами из обоих предыдущих
        random.seed(1)
        history: list = []
        qb.build_word_list("Начальный диктант", history)
        qb.build_word_list("У", history)
        words = qb.build_word_list("Р", history)
        previous = (
            set(STUB_DICTATIONS["Начальный диктант"])
            | set(STUB_DICTATIONS["У"])
        )
        for w in words[4:]:
            assert w in previous

    def test_no_duplicates_in_result(self, qb):
        random.seed(7)
        words = qb.build_word_list("Р", [])
        assert len(words) == len(set(words))

    def test_history_deduplicated(self, qb):
        random.seed(7)
        history: list = []
        qb.build_word_list("У", history)
        qb.build_word_list("У", history)   # повторное прохождение
        assert len(history) == len(set(history))


class TestAvailableDictations:
    def test_full_list_initial_first(self, qb):
        assert qb.get_available_dictations(set()) == STUB_LETTERS

    def test_completed_excluded(self, qb):
        assert qb.get_available_dictations({"Начальный диктант"}) == ["У", "Р"]
        assert qb.get_available_dictations({"У", "Р"}) == ["Начальный диктант"]

    def test_order_is_stable_pedagogical(self, qb):
        available = qb.get_available_dictations({"У"})
        assert available == ["Начальный диктант", "Р"]
