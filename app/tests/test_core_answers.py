"""
Единый компаратор ответов и 5-балльная оценка (ТЗ Этапа 2 §1-2, §4.3):
- регистр не важен, «ё» и «е» — РАЗНЫЕ буквы («ёлка» != «елка»);
- пороги 90/70/50 на всех границах (n = 10 и нестандартные n);
- буква Ё (pin 100001, точки 1+6) доступна во всех буквенных режимах
  (свободный набор, диктант, матрица герконов; в математическом режиме
  Ё — не математический символ, там точки 1+6 — не-буква).
"""

import pytest

from core.answers import MAX_ATTEMPTS, compute_grade, is_correct


class TestComparator:
    @pytest.mark.parametrize("user", ["ёлка", "Ёлка", "ЁЛКА"])
    def test_case_insensitive(self, user):
        # регистр не важен (в словаре «Тома» с заглавной — Д-1)
        assert is_correct(user, "ёлка") is True

    @pytest.mark.parametrize("user,ref", [
        ("ёлка", "елка"),   # ё -> е — ошибка
        ("елка", "ёлка"),   # и наоборот
        ("ЕЛКА", "ёлка"),   # заглавное Е — всё равно другая буква
        ("ёлка", "ЕЛКА"),
        ("ЁЛКА", "елка"),
    ])
    def test_yo_and_e_are_different_letters(self, user, ref):
        # у «ё» и «е» разные комбинации точек Брайля — школьная
        # программа их различает (ТЗ Этапа 2 §2.2)
        assert is_correct(user, ref) is False

    @pytest.mark.parametrize("user,ref", [
        ("ёл", "ёлка"),       # недостающие символы
        ("ёлкаа", "ёлка"),    # лишние символы
        ("", "ёлка"),
        ("ёлка", ""),
    ])
    def test_unequal_length_not_equal(self, user, ref):
        assert is_correct(user, ref) is False

    def test_dictionary_capitalized_word(self):
        assert is_correct("тома", "Тома") is True


class TestGradeFormula:
    # n = 10 (все диктанты приложения из 10 слов): пороги ТЗ §2
    @pytest.mark.parametrize("unsolved,grade", [
        (0, 5), (1, 5),    # p = 100..90 %  -> «5»
        (2, 4), (3, 4),    # p = 80..70 %  -> «4»
        (4, 3), (5, 3),    # p = 60..50 %  -> «3»
        (6, 2), (7, 2), (10, 2),   # p < 50 % -> «2»
    ])
    def test_ten_words(self, unsolved, grade):
        assert compute_grade(10 - unsolved, 10) == grade

    def test_exact_boundaries(self):
        # ровно на пороге — старшая оценка (>=, не >)
        assert compute_grade(9, 10) == 5    # ровно 90 %
        assert compute_grade(7, 10) == 4    # ровно 70 %
        assert compute_grade(5, 10) == 3    # ровно 50 %
        assert compute_grade(18, 20) == 5
        assert compute_grade(14, 20) == 4
        assert compute_grade(10, 20) == 3

    def test_n_is_one(self):
        # досрочный выход после одного слова: решено -> «5», нет -> «2»
        assert compute_grade(1, 1) == 5
        assert compute_grade(0, 1) == 2

    def test_n_is_three(self):
        # n = 3: 3/3 = 100 % -> «5»; 2/3 = 66,7 % -> «3» («4» на n = 3
        # недостижима — 66,7 < 70); 1/3 = 33,3 % -> «2»
        assert compute_grade(3, 3) == 5
        assert compute_grade(2, 3) == 3
        assert compute_grade(1, 3) == 2

    def test_zero_total_raises(self):
        # n = 0: оценка не определена (результат по ТЗ не сохраняется)
        with pytest.raises(ValueError):
            compute_grade(0, 0)

    def test_attempts_is_three(self):
        assert MAX_ATTEMPTS == 3


class TestYoAvailableEverywhere:
    """Буква Ё (pin 100001) доступна во всех буквенных режимах —
    ТЗ Этапа 2 §2.2. Проверка таблиц и реестра ресурсов; пути ввода
    (раскладки, матрица) покрыты в test_trainer_keys / test_arduino_page.
    """

    def test_braille_table_has_yo(self):
        from recognition.braille_table import is_valid, pin_to_char
        assert pin_to_char(100001) == "Ё"
        assert is_valid(100001) is True

    def test_letter_registry_has_yo(self):
        # реестр букв (PNG + .ogg): буква «существует» для тренажёра
        from resources.loader import letters
        assert 100001 in letters

    def test_yo_is_not_a_math_symbol(self):
        # в математическом режиме (ГОСТ Р 58511-2019) точки 1+6 — не
        # математический символ: режим распознавания решает конфликт
        from recognition.math_table import MATH_TABLE
        from recognition.recognizer import resolve
        assert 100001 not in MATH_TABLE
        assert resolve(100001) == "Ё"        # буквенный (по умолчанию)
        assert resolve(100001, MATH_TABLE) == "?"
