"""
Этап 5, ТЗ §3.2-3.4: чистые функции отчётов — агрегация «Частых ошибок»
единым компаратором (регистр, «ё» ≠ «е», второй эталон материалов),
текст сводки, выгрузка Excel с обратным чтением openpyxl и сборщики
данных (двойник БД). PostgreSQL и Qt не нужны.
"""

from reports.builder import build_mistakes, build_report
from reports.errors import collect_task_errors
from reports.export_xlsx import REPORT_COLUMNS, write_report_workbook
from reports.summary import format_summary


def _row(item_id, prompt, correct, student, attempt_no, answer,
         extra=None):
    """Строка get_report_task_attempts в порядке (item_id, attempt_no)."""
    return {"item_id": item_id, "prompt": prompt, "correct": correct,
            "student": student, "attempt_no": attempt_no,
            "answer": answer, "extra_answers": extra}


class TestCollectTaskErrors:
    def test_empty(self):
        assert collect_task_errors([]) == []

    def test_second_etalon_is_not_error(self):
        """Ответ по ВТОРОМУ эталону content_items («Тортилла» при
        «Тортила;Тортилла») — верный, в ошибки не попадает."""
        rows = [_row(1, "Как звали черепаху?", "Тортила", "А", 1,
                     "Тортилла", extra="Тортила;Тортилла")]
        assert collect_task_errors(rows) == []

    def test_case_insensitive_is_not_error(self):
        """Компаратор без учёта регистра: «полено» = «Полено»."""
        rows = [_row(1, "Из чего вырезали Буратино?", "Полено", "А", 1,
                     "полено")]
        assert collect_task_errors(rows) == []

    def test_yo_is_not_e(self):
        """«ё» и «е» — разные буквы: «елка» при эталоне «ёлка» — ошибка."""
        rows = [_row(1, "ёлка", "ёлка", "А", 1, "елка")]
        result = collect_task_errors(rows)
        assert result == [{"prompt": "ёлка", "correct": "ёлка",
                           "last_wrong": "елка", "students": 1,
                           "times": 1}]

    def test_grouping_times_students_last_wrong(self):
        """Один промпт у двух учеников: раз = 2, учеников = 2,
        последний неверный — самая поздняя попытка порядка строк."""
        rows = [
            _row(1, "2 + 6", "8", "Ученик А", 1, "9"),
            _row(1, "2 + 6", "8", "Ученик А", 2, "8"),    # верная
            _row(2, "2 + 6", "8", "Ученик Б", 1, "7"),
        ]
        result = collect_task_errors(rows)
        assert result == [{"prompt": "2 + 6", "correct": "8",
                            "last_wrong": "7", "students": 2,
                            "times": 2}]

    def test_three_fails_one_student(self):
        rows = [
            _row(1, "4 + 4", "8", "Ученик А", 1, "1"),
            _row(1, "4 + 4", "8", "Ученик А", 2, "2"),
            _row(1, "4 + 4", "8", "Ученик А", 3, "3"),
        ]
        assert collect_task_errors(rows) == [
            {"prompt": "4 + 4", "correct": "8", "last_wrong": "3",
             "students": 1, "times": 3}]

    def test_sort_and_limit(self):
        """Сортировка: по «раз» убыванием, затем по заданию; limit —
        максимум записей топа (ТЗ: топ-20)."""
        rows = [
            _row(1, "а", "1", "А", 1, "x"),                  # раз 1
            _row(2, "б", "1", "А", 1, "x"),                  # раз 1
            _row(3, "в", "1", "А", 1, "x"),                  # раз 1
            _row(4, "г", "1", "А", 1, "x"),                  # раз 1
            _row(5, "много", "1", "А", 1, "x"),
            _row(5, "много", "1", "А", 2, "y"),              # раз 2
        ]
        result = collect_task_errors(rows, limit=3)
        assert [(t["prompt"], t["times"]) for t in result] == \
            [("много", 2), ("а", 1), ("б", 1)]

    def test_limit_zero(self):
        rows = [_row(1, "а", "1", "А", 1, "x")]
        assert collect_task_errors(rows, limit=0) == []


class TestFormatSummary:
    def test_empty_selection_says_no_data(self):
        """Пустая выборка — «нет данных», не пустое молчание (ТЗ §1.3)."""
        assert format_summary(
            {"works": 0, "avg_grade": None, "first_solved": 0,
             "first_total": 0}) == "нет данных"

    def test_full_summary(self):
        text = format_summary(
            {"works": 16, "avg_grade": 4.4, "first_solved": 108,
             "first_total": 143})
        assert text == ("Работ: 16 · Средний балл: 4.4"
                        " · С первой попытки: 108 из 143 (76 %)")

    def test_null_average_shown_as_dash(self):
        text = format_summary(
            {"works": 2, "avg_grade": None, "first_solved": 0,
             "first_total": 5})
        assert "Средний балл: —" in text
        assert "С первой попытки: 0 из 5 (0 %)" in text

    def test_first_share_no_tasks(self):
        text = format_summary(
            {"works": 1, "avg_grade": 5.0, "first_solved": 0,
             "first_total": 0})
        assert "С первой попытки: нет данных" in text


class TestExportXlsx:
    ROWS = [
        {"date": "2026-12-05", "student": "Демо 1", "class": 2,
         "subject": "диктанты (буквы)", "topic": "У", "solved": 10,
         "total": 10, "grade": 5, "completed": True},
        {"date": "2026-12-06", "student": "Демо 2", "class": None,
         "subject": "математика", "topic": "Примеры, 2 класс",
         "solved": 8, "total": 10, "grade": None, "completed": False},
    ]
    SUMMARY = {"works": 2, "avg_grade": 4.5, "first_solved": 17,
               "first_total": 20}
    MISTAKES = {
        "words": [("лук", 2), ("мак", 1)],
        "tasks": [{"prompt": "2 + 6", "correct": "8", "last_wrong": "7",
                   "students": 2, "times": 2}],
    }

    def test_roundtrip_table_and_types(self, tmp_path):
        """Файл создаётся; строки совпадают с фильтром: числа — числами
        (int), даты — ISO-текстом, NULL — пустой ячейкой (ТЗ §3.4)."""
        from openpyxl import load_workbook

        path = tmp_path / "отчёт_2026-12-14.xlsx"
        write_report_workbook(path, self.ROWS, self.SUMMARY, self.MISTAKES)
        assert path.exists()
        wb = load_workbook(path)
        assert wb.sheetnames == ["Отчёт", "Ошибки"]
        ws = wb["Отчёт"]
        assert [c.value for c in ws[1]] == REPORT_COLUMNS
        first = [c.value for c in ws[2]]
        assert first == ["2026-12-05", "Демо 1", 2, "диктанты (буквы)",
                         "У", 10, 10, 5, "да"]
        assert isinstance(first[5], int) and isinstance(first[6], int)
        second = [c.value for c in ws[3]]
        # класс и оценка NULL — пустые ячейки, «Завершён» — «нет»
        assert second == ["2026-12-06", "Демо 2", None, "математика",
                         "Примеры, 2 класс", 8, 10, None, "нет"]

    def test_roundtrip_summary_block(self, tmp_path):
        from openpyxl import load_workbook

        path = tmp_path / "отчёт.xlsx"
        write_report_workbook(path, self.ROWS, self.SUMMARY, self.MISTAKES)
        ws = load_workbook(path)["Отчёт"]
        values = [c.value for row in ws.iter_rows() for c in row]
        assert "Сводка" in values
        assert values[values.index("Работ") + 1] == 2
        assert values[values.index("Средний балл") + 1] == 4.5
        assert values[values.index("Решено с первой попытки") + 1] == 17
        assert "85 %" in values          # 17/20

    def test_roundtrip_errors_sheet(self, tmp_path):
        from openpyxl import load_workbook

        path = tmp_path / "отчёт.xlsx"
        write_report_workbook(path, self.ROWS, self.SUMMARY, self.MISTAKES)
        err = load_workbook(path)["Ошибки"]
        rows = [[c.value for c in row] for row in err.iter_rows()]
        # openpyxl дополняет строки до ширины листа None — сверяем хвосты
        assert rows[0][:2] == ["Слова диктантов", "Повторов"]
        assert rows[1][:2] == ["лук", 2]
        assert rows[2][:2] == ["мак", 1]
        assert rows[4] == ["Задание", "Последний неверный ответ",
                           "Правильный ответ", "Учеников", "Раз"]
        assert rows[5] == ["2 + 6", "7", "8", 2, 2]

    def test_empty_report_still_valid_file(self, tmp_path):
        """Пустая выборка: файл с заголовками и «нет данных» в сводке."""
        from openpyxl import load_workbook

        path = tmp_path / "пустой.xlsx"
        write_report_workbook(
            path, [], {"works": 0, "avg_grade": None, "first_solved": 0,
                       "first_total": 0}, {"words": [], "tasks": []})
        wb = load_workbook(path)
        ws = wb["Отчёт"]
        values = [c.value for row in ws.iter_rows() for c in row]
        assert values[:9] == REPORT_COLUMNS
        assert values[values.index("Средний балл") + 1] == "нет данных"
        assert values[values.index("Решено с первой попытки") + 1] \
            == "нет данных"
        err = wb["Ошибки"]
        assert [c.value for c in err[1]][:2] == ["Слова диктантов",
                                                  "Повторов"]


class _FakeDB:
    """Двойник StudentDB для сборщиков: фиксирует вызовы, отдаёт
    заготовки."""

    def __init__(self):
        self.calls = []

    def get_report_rows(self, student=None, klass=None, subject=None,
                        date_from=None):
        self.calls.append(("rows", student, klass, subject, date_from))
        return ["строка"]

    def get_report_summary(self, student=None, klass=None, subject=None,
                           date_from=None):
        self.calls.append(("summary", student, klass, subject, date_from))
        return {"works": 1, "avg_grade": 5.0, "first_solved": 9,
                "first_total": 10}

    def get_report_dictation_mistakes(self, student=None, klass=None,
                                      subject=None, date_from=None,
                                      limit=20):
        self.calls.append(("words", student, klass, subject, date_from,
                           limit))
        return [("лук", 1)]

    def get_report_task_attempts(self, student=None, klass=None,
                                 subject=None, date_from=None):
        self.calls.append(("attempts", student, klass, subject, date_from))
        return [_row(1, "2 + 6", "8", "А", 1, "9")]


class TestBuilders:
    def test_build_report_one_filter_for_rows_and_summary(self):
        db = _FakeDB()
        report = build_report(db, student="Демо 1", klass=2,
                              subject="математика", date_from="2026-12-01")
        assert report["rows"] == ["строка"]
        assert report["summary"]["works"] == 1
        assert db.calls == [
            ("rows", "Демо 1", 2, "математика", "2026-12-01"),
            ("summary", "Демо 1", 2, "математика", "2026-12-01"),
        ]

    def test_build_mistakes_aggregates_with_comparator(self):
        db = _FakeDB()
        mistakes = build_mistakes(db, klass=3, limit=5)
        assert mistakes["words"] == [("лук", 1)]
        assert mistakes["tasks"] == [
            {"prompt": "2 + 6", "correct": "8", "last_wrong": "9",
             "students": 1, "times": 1}]
        assert db.calls == [
            ("words", None, 3, None, None, 5),
            ("attempts", None, 3, None, None),
        ]
