"""
Этап 4, ТЗ §5.1: парсер xlsx-шаблона материалов.

Проверяются: реальный шаблон из templates/ (самопроверка — он же
демо-данные двух предметов), валидные и невалидные строки, пустые
строки, несколько эталонов, «ё», регистр, ответы с цифрами/пробелами/
знаками препинания отклоняются с номером строки, два предмета в одном
файле попадают каждый в свой предмет, ошибки уровня файла (ContentFileError
с русским текстом), сбор тренировки build_training_tasks (10 из большего,
меньше 10 — все, типы перемешаны, эталоны в Task.accepted).
"""

from pathlib import Path
from random import Random

import pytest

from content.parser import (
    ContentFileError,
    ContentRow,
    RowError,
    build_training_tasks,
    parse_workbook,
)

# Корень репозитория (app/tests/ → app/ → release_candidate/)
REPO_ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = REPO_ROOT / "templates" / "шаблон_материалов.xlsx"

HEADERS_ROW = [5, "литература", "Буратино", "диктант", "Буратино", ""]


def _write_workbook(path, rows, header=True):
    """Книга Excel с одним листом; header=False — файл без заголовков."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Материалы"
    if header:
        ws.append(["Класс", "Предмет", "Тема", "Тип", "Текст", "Ответы"])
    for row in rows:
        ws.append(list(row))
    wb.save(path)


# ── Самопроверка: шаблон из templates/ загружается ────────────────

class TestTemplateSelfCheck:
    def test_template_parses_clean(self):
        """Шаблон целиком валиден: ни одной отклонённой строки."""
        valid, rejected = parse_workbook(TEMPLATE)
        assert rejected == []
        assert len(valid) == 23

    def test_template_two_subjects_classes_topics(self):
        """Демо-данные: два предмета, классы 5–6, темы каждого предмета."""
        valid, _ = parse_workbook(TEMPLATE)
        subjects = {r.subject for r in valid}
        assert subjects == {"литература", "русский язык"}
        assert {r.klass for r in valid} == {5, 6}
        assert {r.topic for r in valid if r.subject == "литература"} == \
            {"Буратино", "Дубровский"}
        assert {r.topic for r in valid if r.subject == "русский язык"} == \
            {"Состав слова", "Лексика"}

    def test_template_both_kinds_and_etalons(self):
        """Оба типа заданий; диктант с пустыми ответами — эталон = слово;
        несколько эталонов («Тортила;Тортилла») на месте."""
        valid, _ = parse_workbook(TEMPLATE)
        kinds = {r.kind for r in valid}
        assert kinds == {"диктант", "вопрос"}
        buratino = next(r for r in valid if r.text == "Буратино")
        assert buratino.kind == "диктант" and buratino.answers == ("Буратино",)
        tortila = next(r for r in valid if "черепаху" in r.text)
        assert tortila.answers == ("Тортила", "Тортилла")
        yola = next(r for r in valid if r.text == "ёлка")
        assert yola.kind == "диктант" and yola.answers == ("ёлка",)


# ── Валидные строки ────────────────────────────────────────────────

class TestValidRows:
    def test_simple_row(self, tmp_path):
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [HEADERS_ROW])
        valid, rejected = parse_workbook(f)
        assert rejected == []
        assert valid == [ContentRow(
            5, "литература", "Буратино", "диктант", "Буратино",
            ("Буратино",))]

    def test_dictant_own_answers(self, tmp_path):
        """Диктант с заполненной колонкой «Ответы» — эталоны берутся из
        неё (ТЗ §1: «для диктанта можно пусто», а если заполнено —
        это эталоны)."""
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [
            [5, "литература", "Буратино", "диктант", "Ёлка", "ёлка;Елка"],
        ])
        valid, _ = parse_workbook(f)
        assert valid[0].answers == ("ёлка", "Елка")

    def test_question_several_etalons_and_case(self, tmp_path):
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [
            [5, "литература", "Тема", "вопрос", "Вопрос?", "Карло;КАРЛО;карло"],
        ])
        valid, _ = parse_workbook(f)
        assert valid[0].answers == ("Карло", "КАРЛО", "карло")

    def test_yo_letter_is_valid_word(self, tmp_path):
        """«ё» — русская буква: слова с ней валидны (ТЗ §1)."""
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [
            [6, "русский язык", "Тема", "диктант", "ёлка", ""],
            [6, "русский язык", "Тема", "вопрос", "Ёлка зелёная?", "Ёлка"],
        ])
        valid, rejected = parse_workbook(f)
        assert rejected == []
        assert [r.text for r in valid] == ["ёлка", "Ёлка зелёная?"]
        assert valid[0].answers == ("ёлка",)
        assert valid[1].answers == ("Ёлка",)

    def test_class_float_and_string_digits(self, tmp_path):
        """Числовой класс приходит числом (в т.ч. 5.0), текстовый —
        цифрами; оба варианта валидны."""
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [
            [5.0, "русский язык", "Тема", "диктант", "слово", ""],
            ["6", "русский язык", "Тема", "диктант", "второе", ""],
        ])
        valid, rejected = parse_workbook(f)
        assert rejected == []
        assert [r.klass for r in valid] == [5, 6]

    def test_two_subjects_same_file(self, tmp_path):
        """Предметы в одном файле можно смешивать (ТЗ §1): каждая строка
        относится к своему предмету."""
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [
            [5, "литература", "Буратино", "вопрос", "Вопрос 1?", "да"],
            [5, "русский язык", "Тема", "вопрос", "Вопрос 2?", "нет"],
            [6, "природоведение", "Тема", "диктант", "природа", ""],
        ])
        valid, rejected = parse_workbook(f)
        assert rejected == []
        assert [r.subject for r in valid] == \
            ["литература", "русский язык", "природоведение"]

    def test_empty_rows_skipped_silently(self, tmp_path):
        """Пустые строки листа пропускаются молча (ТЗ §1)."""
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [
            HEADERS_ROW,
            [None, None, None, None, None, None],
            ["", "", "", "", "", ""],
            [5, "литература", "Буратино", "диктант", "Мальвина", ""],
            [None, None, None, None, None, None],
        ])
        valid, rejected = parse_workbook(f)
        assert rejected == []
        assert len(valid) == 2

    def test_trailing_semicolon_in_answers(self, tmp_path):
        """«Карло;» — пустые куски между точками с запятой не считаются
        эталонами и не ломают строку."""
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [
            [5, "литература", "Тема", "вопрос", "Вопрос?", "Карло;;"],
        ])
        valid, rejected = parse_workbook(f)
        assert rejected == []
        assert valid[0].answers == ("Карло",)


# ── Невалидные строки: отклоняются с номером строки и причиной ─────

class TestRejectedRows:
    def _rejected(self, tmp_path, rows):
        f = tmp_path / "t.xlsx"
        _write_workbook(f, rows)
        valid, rejected = parse_workbook(f)
        return valid, rejected

    def test_bad_class_rejected_with_row_number(self, tmp_path):
        valid, rejected = self._rejected(tmp_path, [
            [12, "литература", "Тема", "диктант", "слово", ""],     # вне 1..11
            ["пять", "литература", "Тема", "диктант", "слово", ""],  # не число
            [None, "литература", "Тема", "диктант", "слово", ""],    # пусто
            [0, "литература", "Тема", "диктант", "слово", ""],       # вне 1..11
            [5, "литература", "Тема", "диктант", "слово", ""],       # валидная
        ])
        assert len(valid) == 1
        assert [r.row_no for r in rejected] == [2, 3, 4, 5]
        for err in rejected:
            assert "класс" in err.reason

    def test_empty_subject_topic_text_rejected(self, tmp_path):
        valid, rejected = self._rejected(tmp_path, [
            [5, "", "Тема", "диктант", "слово", ""],
            [5, "литература", "  ", "диктант", "слово", ""],
            [5, "литература", "Тема", "вопрос", "", "да"],
        ])
        assert valid == []
        assert [r.row_no for r in rejected] == [2, 3, 4]
        assert "предмет" in rejected[0].reason
        assert "тема" in rejected[1].reason
        assert "текст" in rejected[2].reason

    def test_kind_must_be_exact(self, tmp_path):
        """«Тип» — ровно «диктант» или «вопрос»: регистр и опечатки
        отклоняются (ТЗ §1)."""
        valid, rejected = self._rejected(tmp_path, [
            [5, "литература", "Тема", "Диктант", "слово", ""],
            [5, "литература", "Тема", "тест", "слово", ""],
            [5, "литература", "Тема", "вопрос", "Вопрос?", "да"],
        ])
        assert len(valid) == 1
        assert [r.row_no for r in rejected] == [2, 3]
        assert "диктант" in rejected[0].reason

    def test_dictation_word_with_bad_chars_rejected(self, tmp_path):
        """Слово диктанта — одно слово из русских букв (ТЗ §1)."""
        valid, rejected = self._rejected(tmp_path, [
            [5, "литература", "Тема", "диктант", "папа Карло", ""],  # пробел
            [5, "литература", "Тема", "диктант", "5слово", ""],      # цифра
            [5, "литература", "Тема", "диктант", "кто-то", ""],      # дефис
            [5, "литература", "Тема", "диктант", "word", ""],        # латиница
        ])
        assert valid == []
        assert [r.row_no for r in rejected] == [2, 3, 4, 5]

    def test_answers_with_bad_chars_rejected(self, tmp_path):
        """Ответы с цифрами, пробелами и знаками препинания отклоняются
        с номером строки (ТЗ §5.1): ученик набирает только буквы."""
        valid, rejected = self._rejected(tmp_path, [
            [5, "литература", "Тема", "вопрос", "Вопрос 1?", "5"],
            [5, "литература", "Тема", "вопрос", "Вопрос 2?", "Папа Карло"],
            [5, "литература", "Тема", "вопрос", "Вопрос 3?", "кто-то"],
            [5, "литература", "Тема", "вопрос", "Вопрос 4?", "Карло;папа Карло"],
        ])
        assert valid == []
        assert [r.row_no for r in rejected] == [2, 3, 4, 5]
        for err in rejected:
            assert "ответ" in err.reason

    def test_question_without_answers_rejected(self, tmp_path):
        """Вопросу без ответа нечего проверять — строка отклоняется
        (ТЗ §1: колонка «Ответы» обязательна для вопроса)."""
        valid, rejected = self._rejected(tmp_path, [
            [5, "литература", "Тема", "вопрос", "Вопрос?", None],
        ])
        assert valid == []
        assert rejected[0].row_no == 2
        assert "ответ" in rejected[0].reason

    def test_valid_rows_load_despite_rejected(self, tmp_path):
        """Нарушение = отклоняется только своя строка; остальные
        загружаются (ТЗ §1)."""
        valid, rejected = self._rejected(tmp_path, [
            [5, "литература", "Тема", "вопрос", "Вопрос?", "Карло"],
            ["х", "литература", "Тема", "вопрос", "Вопрос?", "Карло"],
            [5, "литература", "Тема", "диктант", "слово", ""],
        ])
        assert len(valid) == 2
        assert len(rejected) == 1 and rejected[0].row_no == 3


# ── Ошибки уровня файла ────────────────────────────────────────────

class TestFileErrors:
    def test_missing_file(self, tmp_path):
        with pytest.raises(ContentFileError) as e:
            parse_workbook(tmp_path / "нет_такого_файла.xlsx")
        assert "Файл не найден" in str(e.value)

    def test_not_xlsx_suffix(self, tmp_path):
        f = tmp_path / "материалы.csv"
        f.write_text("Класс;Предмет", encoding="utf-8")
        with pytest.raises(ContentFileError) as e:
            parse_workbook(f)
        assert ".xlsx" in str(e.value)

    def test_broken_file(self, tmp_path):
        """Не-xlsx с расширением .xlsx (повреждён) — понятная ошибка."""
        f = tmp_path / "битый.xlsx"
        f.write_bytes(b"not an excel file at all")
        with pytest.raises(ContentFileError) as e:
            parse_workbook(f)
        assert "Не удалось открыть" in str(e.value)

    def test_no_header_row(self, tmp_path):
        f = tmp_path / "t.xlsx"
        _write_workbook(f, [HEADERS_ROW], header=False)
        with pytest.raises(ContentFileError) as e:
            parse_workbook(f)
        assert "заголовки" in str(e.value)

    def test_wrong_headers(self, tmp_path):
        f = tmp_path / "t.xlsx"
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.append(["Год", "Предмет", "Тема", "Тип", "Текст", "Ответы"])
        wb.save(f)
        with pytest.raises(ContentFileError) as e:
            parse_workbook(f)
        assert "заголовки" in str(e.value)


# ── Сбор тренировки из материалов (ТЗ §4.4, §4.7) ──────────────────

class TestBuildTrainingTasks:
    ROWS = [
        ContentRow(5, "литература", "Тема", "диктант", f"слово{i}", (f"слово{i}",))
        for i in range(12)
    ] + [
        ContentRow(5, "литература", "Тема", "вопрос", f"Вопрос {i}?", ("да",))
        for i in range(3)
    ]

    def test_more_than_ten_sampled(self):
        tasks = build_training_tasks(self.ROWS, rng=Random(42))
        assert len(tasks) == 10
        assert all(isinstance(t.prompt, str) for t in tasks)

    def test_less_than_ten_takes_all(self):
        rows = self.ROWS[:4]
        tasks = build_training_tasks(rows, rng=Random(1))
        assert len(tasks) == 4
        assert {t.prompt for t in tasks} == {r.text for r in rows}

    def test_kinds_mixed(self):
        """Типы «диктант» и «вопрос» перемешиваются: в наборе из
        достаточно больших данных есть оба (ТЗ §4.4)."""
        for seed in range(5):
            tasks = build_training_tasks(self.ROWS, rng=Random(seed))
            kinds = {t.kind for t in tasks}
            assert kinds == {"диктант", "вопрос"}

    def test_task_fields(self):
        row = ContentRow(5, "литература", "Тема", "вопрос",
                         "Как звали папу Буратино?", ("Карло", "Карло2"))
        tasks = build_training_tasks([row], rng=Random(0))
        task = tasks[0]
        # prompt = слово/вопрос, correct = первый эталон, решение — по
        # любому эталону (accepted), озвучка = слово/вопрос
        assert task.prompt == "Как звали папу Буратино?"
        assert task.correct == "Карло"
        assert task.accepted == ("Карло", "Карло2")
        assert task.speech == "Как звали папу Буратино?"
        assert task.kind == "вопрос"

    def test_dict_rows_from_db(self):
        """Формат StudentDB.get_content_tasks (dict с kind/text/answers)
        собирается в те же Task — путь экрана «Предметы» (Д-28)."""
        rows = [
            {"kind": "диктант", "text": "ёлка", "answers": ["ёлка"]},
            {"kind": "вопрос", "text": "Вопрос?", "answers": ["Тортила",
                                                              "Тортилла"]},
        ]
        tasks = build_training_tasks(rows, rng=Random(3))
        # порядок перемешан — ищем по типу, не по индексу
        by_kind = {t.kind: t for t in tasks}
        assert set(by_kind) == {"диктант", "вопрос"}
        assert by_kind["диктант"].correct == "ёлка"
        assert by_kind["диктант"].accepted == ("ёлка",)
        assert by_kind["вопрос"].correct == "Тортила"
        assert by_kind["вопрос"].accepted == ("Тортила", "Тортилла")
