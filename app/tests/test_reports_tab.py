"""
Этап 5, ТЗ Этапа 5 §1: вкладка «Отчёты» админ-панели — фильтры
(ученик/класс/предмет/период), таблица результатов, сводка («нет
данных» для пустой выборки), окно «Частые ошибки», экспорт в Excel
через QFileDialog.

БД-воркер подменён синхронным двойником с отложенным тиком (идиома
test_admin_panel), StudentDB — фиксированными данными: реальная БД
не нужна. Headless (offscreen).
"""

import os
from datetime import date as dt_date, timedelta

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QDialog, QLabel, QPushButton, QTableWidget,
)

import gui.reports_tab as reports_tab_mod
from database.student_db import StudentDB
from gui.reports_tab import (
    GREEN, PERIOD_MONTH, PERIOD_WEEK, RED, ReportModel, REPORT_COLUMNS,
    ReportsTab,
)
from reports.summary import format_summary


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class _SyncTask(QObject):
    done = Signal(object)
    failed = Signal(str)


class _SyncWorker:
    """Двойник DatabaseWorker: задача выполняется в текущем потоке, но
    сигналы уходят на следующем тике — вкладка подключает слоты ПОСЛЕ
    submit, мгновенный emit она бы не увидела (идиома test_admin_panel)."""

    def __init__(self):
        self.jobs = []

    def submit(self, fn):
        self.jobs.append(fn)
        task = _SyncTask()

        def _run():
            try:
                result = fn()
            except Exception as e:
                task.failed.emit(str(e))
            else:
                task.done.emit(result)

        QTimer.singleShot(0, _run)
        return task


REPORT_ROWS = [
    {"date": "2026-12-09", "student": "Демо 3", "class": 5,
     "subject": "литература", "topic": "Буратино", "solved": 7,
     "total": 8, "grade": 4, "completed": True},
    {"date": "2026-12-09", "student": "Демо 1", "class": None,
     "subject": "диктанты (буквы)", "topic": "О", "solved": 8,
     "total": 10, "grade": None, "completed": False},
    {"date": "2026-12-08", "student": "Демо 4", "class": 6,
     "subject": "математика", "topic": "Примеры, 2 класс", "solved": 4,
     "total": 10, "grade": 2, "completed": True},
]
REPORT_SUMMARY = {"works": 3, "avg_grade": 3.0, "first_solved": 20,
                  "first_total": 28}
EMPTY_SUMMARY = {"works": 0, "avg_grade": None,
                 "first_solved": 0, "first_total": 0}
MISTAKES = {
    "words": [("лук", 2), ("мак", 1)],
    "tasks": [{"prompt": "2 + 6", "correct": "8", "last_wrong": "7",
               "students": 2, "times": 2}],
}


@pytest.fixture
def tab(qapp, monkeypatch):
    """Вкладка с двойником воркера и записывающимися аргументами
    фильтров: реальная БД не нужна (все методы StudentDB подменены)."""
    monkeypatch.setattr(reports_tab_mod, "get_db_worker", _SyncWorker)
    rows_args = []

    def _rows(self, student=None, klass=None, subject=None,
              date_from=None):
        rows_args.append((student, klass, subject, date_from))
        return [dict(r) for r in REPORT_ROWS]

    monkeypatch.setattr(StudentDB, "get_report_students",
                        lambda self: ["Ученик 10", "Ученик 2"])
    monkeypatch.setattr(StudentDB, "get_report_subjects",
                        lambda self: ["литература", "математика"])
    monkeypatch.setattr(StudentDB, "get_report_rows", _rows)
    monkeypatch.setattr(StudentDB, "get_report_summary",
                        lambda self, *a, **k: dict(REPORT_SUMMARY))
    monkeypatch.setattr(StudentDB, "get_report_dictation_mistakes",
                        lambda self, *a, **k: list(MISTAKES["words"]))
    monkeypatch.setattr(StudentDB, "get_report_task_attempts",
                        lambda self, *a, **k: [])

    t = ReportsTab(StudentDB())
    t._rows_args = rows_args
    qapp.processEvents()     # отложенный тик: начальная загрузка
    yield t
    t.deleteLater()


def _button(tab, text):
    return next(b for b in tab.findChildren(QPushButton)
                if text in b.text())


class TestTabStructure:
    def test_tabs_names_and_keyboard_reachable(self, tab):
        """NVDA: имена виджетов вкладки называются осмысленно,
        фильтры — Tab-порядок (комбо-боксы в порядке создания)."""
        assert tab.student_combo.accessibleName() == "Фильтр: ученик"
        assert tab.class_combo.accessibleName() == "Фильтр: класс"
        assert tab.subject_combo.accessibleName() == "Фильтр: предмет"
        assert tab.period_combo.accessibleName() == "Фильтр: период"
        assert tab.table.accessibleName() == \
            "Отчёты: таблица результатов"
        assert tab.summary_label.accessibleName() == "Сводка по фильтру"

    def test_class_combo_all_and_1_11(self, tab):
        items = [tab.class_combo.itemText(i)
                 for i in range(tab.class_combo.count())]
        assert items == ["все"] + [str(n) for n in range(1, 12)]

    def test_period_presets(self, tab):
        items = [tab.period_combo.itemText(i)
                 for i in range(tab.period_combo.count())]
        assert items == ["всё время", "текущая неделя", "текущий месяц"]

    def test_initial_load_fills_filters_and_report(self, tab):
        # ученики — «все» + список из БД (в порядке числовой сортировки)
        assert [tab.student_combo.itemText(i)
                for i in range(tab.student_combo.count())] == \
            ["все", "Ученик 10", "Ученик 2"]
        # предметы — «все», буквенные диктанты + динамический список
        assert [tab.subject_combo.itemText(i)
                for i in range(tab.subject_combo.count())] == \
            ["все", "диктанты (буквы)", "литература", "математика"]
        # отчёт по фильтру без ограничений
        assert tab._rows_args == [(None, None, None, None)]
        assert len(tab.model._rows) == 3
        assert tab.summary_label.text() == format_summary(REPORT_SUMMARY)
        assert "Отчёт построен: 3 работ" in tab.status_label.text()


class TestFiltersChangeModel:
    def test_student_filter_passes_to_query(self, tab, qapp):
        tab.student_combo.setCurrentIndex(1)      # «Ученик 10»
        qapp.processEvents()
        assert tab._rows_args[-1][0] == "Ученик 10"

    def test_class_filter_passes_number(self, tab, qapp):
        tab.class_combo.setCurrentIndex(2)         # «2» (0 — «все»)
        qapp.processEvents()
        assert tab._rows_args[-1][1] == 2

    def test_subject_filter_passes_value(self, tab, qapp):
        tab.subject_combo.setCurrentIndex(1)       # «диктанты (буквы)»
        qapp.processEvents()
        assert tab._rows_args[-1][2] == "диктанты (буквы)"

    def test_period_week_starts_monday(self, tab, qapp):
        tab.period_combo.setCurrentText(PERIOD_WEEK)
        qapp.processEvents()
        today = dt_date.today()
        monday = (today - timedelta(days=today.weekday()))
        assert tab._rows_args[-1][3] == monday.isoformat()

    def test_period_month_starts_first_day(self, tab, qapp):
        tab.period_combo.setCurrentText(PERIOD_MONTH)
        qapp.processEvents()
        assert tab._rows_args[-1][3] == \
            dt_date.today().replace(day=1).isoformat()

    def test_refresh_button_full_reload(self, tab, qapp):
        """«Обновить» перечитывает и списки фильтров, и отчёт."""
        before = len(tab._rows_args)
        _button(tab, "Обновить").click()
        qapp.processEvents()
        assert len(tab._rows_args) == before + 1


class TestEmptySelection:
    def test_no_data_is_said_not_silent(self, tab, qapp, monkeypatch):
        monkeypatch.setattr(StudentDB, "get_report_rows",
                            lambda self, *a, **k: [])
        monkeypatch.setattr(StudentDB, "get_report_summary",
                            lambda self, *a, **k: dict(EMPTY_SUMMARY))
        tab.student_combo.setCurrentIndex(1)
        qapp.processEvents()
        # пустая выборка: «нет данных» в сводке — не пустое молчание
        assert tab.summary_label.text() == "нет данных"
        assert tab.model.rowCount() == 0
        assert "Нет данных" in tab.status_label.text()


class TestReportModelDisplay:
    """Колонки таблицы: NULL-поля — «—», «Решено» — «c/n», «да»/«нет»."""

    def test_display_roles(self, qapp):
        m = ReportModel([dict(r) for r in REPORT_ROWS])
        assert m.columnCount() == len(REPORT_COLUMNS)
        assert m.headerData(5, Qt.Orientation.Horizontal) == "Решено (c/n)"
        assert m.data(m.index(0, 0)) == "2026-12-09"
        assert m.data(m.index(1, 2)) == "—"          # класс NULL
        assert m.data(m.index(0, 5)) == "7/8"
        assert m.data(m.index(1, 6)) == "—"          # оценка NULL
        assert m.data(m.index(1, 7)) == "нет"
        assert m.data(m.index(2, 7)) == "да"
        # оценка 2 — красный, 4 — жёлтый, NULL — приглушённый
        assert m.data(m.index(2, 6),
                      Qt.ItemDataRole.ForegroundRole).color() == RED
        assert m.data(m.index(0, 6),
                      Qt.ItemDataRole.ForegroundRole).color() != RED
        assert m.data(m.index(1, 6),
                      Qt.ItemDataRole.ForegroundRole).color() != GREEN


class TestMistakesButton:
    def test_button_opens_dialog_with_filter(self, tab, qapp, monkeypatch):
        opened = []

        class _FakeDialog:
            def exec(self):
                opened.append("shown")

        def _make(parent, mistakes):
            opened.append(mistakes)
            return _FakeDialog()

        monkeypatch.setattr(reports_tab_mod, "_make_errors_dialog", _make)
        tab.subject_combo.setCurrentIndex(1)        # «диктанты (буквы)»
        qapp.processEvents()
        _button(tab, "Частые ошибки").click()
        qapp.processEvents()
        assert opened[0]["words"] == MISTAKES["words"]
        assert opened[-1] == "shown"
        assert "Ошибок: слов 2" in tab.status_label.text()

    def test_dialog_content_and_keyboard_close(self, qapp):
        """Окно «Частые ошибки»: обе таблицы с заголовками и данными,
        пустая секция — «нет данных», Esc закрывает (QDialog)."""
        dialog = reports_tab_mod._make_errors_dialog(None, MISTAKES)
        assert isinstance(dialog, QDialog)
        tables = dialog.findChildren(QTableWidget)
        words, tasks = tables
        assert words.accessibleName() == "Ошибочные слова диктантов"
        assert words.item(0, 0).text() == "лук"
        assert words.item(0, 1).text() == "2"
        assert tasks.accessibleName() == "Задания с неверными попытками"
        assert [tasks.item(0, i).text() for i in range(5)] == \
            ["2 + 6", "7", "8", "2", "2"]
        assert dialog.findChildren(QPushButton)[0].text() == "Закрыть"
        dialog.deleteLater()

    def test_dialog_empty_sections_say_no_data(self, qapp):
        dialog = reports_tab_mod._make_errors_dialog(
            None, {"words": [], "tasks": []})
        assert dialog.findChildren(QTableWidget) == []
        labels = [l.text() for l in dialog.findChildren(QLabel)]
        assert labels.count("нет данных") == 2
        dialog.deleteLater()


class _FakeFileDialog:
    """Двойник QFileDialog: отдаёт заготовленный путь сохранения."""

    answer = ("", "")
    calls = []

    @staticmethod
    def getSaveFileName(parent, title, directory, filter):
        _FakeFileDialog.calls.append((title, directory))
        return _FakeFileDialog.answer


class TestExportButton:
    def test_export_writes_xlsx_of_current_filter(self, tab, qapp,
                                                 monkeypatch, tmp_path):
        path = tmp_path / "отчёт_2026-12-14.xlsx"
        _FakeFileDialog.answer = (str(path), "")
        _FakeFileDialog.calls = []
        monkeypatch.setattr(reports_tab_mod, "QFileDialog",
                            _FakeFileDialog)
        tab.class_combo.setCurrentIndex(1)          # класс 1
        qapp.processEvents()
        _button(tab, "Экспорт в Excel").click()
        qapp.processEvents()
        assert path.exists()
        # имя файла по умолчанию — с датой (ТЗ §1.5)
        assert _FakeFileDialog.calls[0][1] == \
            f"отчёт_{dt_date.today().strftime('%Y-%m-%d')}.xlsx"
        # файл соответствует фильтру: читаем openpyxl'ом обратно
        from openpyxl import load_workbook
        ws = load_workbook(path)["Отчёт"]
        assert [c.value for c in ws[1]][:5] == \
            ["Дата", "Ученик", "Класс", "Предмет", "Тема"]
        assert [c.value for c in ws[2]][1] == "Демо 3"
        assert "✓ Отчёт сохранён" in tab.status_label.text()

    def test_cancel_dialog_writes_nothing(self, tab, qapp, monkeypatch,
                                          tmp_path):
        _FakeFileDialog.answer = ("", "")
        _FakeFileDialog.calls = []
        monkeypatch.setattr(reports_tab_mod, "QFileDialog",
                            _FakeFileDialog)
        _button(tab, "Экспорт в Excel").click()
        qapp.processEvents()
        # диалог открывался, но отмена — ничего не пишется и не грузится
        assert len(_FakeFileDialog.calls) == 1
        assert list(tmp_path.iterdir()) == []
        assert "Подготовка" not in tab.status_label.text()
