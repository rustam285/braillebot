"""
Этап 2 (ТЗ §3): столбцы «Класс», «Не решено», «Незавершённых» в
админ-панели; редактирование класса ученика (1..11 / «не задан»,
клавиатурный диалог, сохранение в БД, отмена без изменений).
БД-воркер подменён синхронным двойником, запросы — фиксированными
данными: реальная БД не нужна (идиома test_save_result_upsert).
Headless (offscreen).

Этап 4 (ТЗ §3): кнопка «Импорт материалов (Excel)» — выбор файла,
отчёт «Загружено N / обновлено M / отклонено K» с номерами строк,
ошибки уровня файла понятным русским текстом.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication, QPushButton

import gui.admin_panel as admin_mod
import gui.reports_tab as reports_tab_mod
from gui.admin_panel import AdminPanel, COLUMNS, RED, YELLOW, MUTED


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


ROWS = [
    {
        "student_id": "Ученик 1", "class": None,
        "total_dictations": 2, "total_errors": 3, "avg_grade": 4.5,
        "last_date": "2026-12-05", "total_unsolved": 1, "unfinished": 1,
    },
    {
        "student_id": "Ученик 2", "class": 5,
        "total_dictations": 1, "total_errors": 0, "avg_grade": 5.0,
        "last_date": "2026-12-04", "total_unsolved": 0, "unfinished": 0,
    },
]

# Пустая сводка отчёта (форма get_report_summary)
EMPTY_SUMMARY = {"works": 0, "avg_grade": None,
                 "first_solved": 0, "first_total": 0}


class _SyncTask(QObject):
    done = Signal(object)
    failed = Signal(str)


class _SyncWorker(QObject):
    """Двойник DatabaseWorker: задача выполняется в текущем потоке, но
    сигналы уходят на следующем тике цикла событий — панель подключает
    слоты ПОСЛЕ submit, мгновенный emit она бы не увидела."""

    def __init__(self):
        super().__init__()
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


class _FakeInputDialog:
    """Двойник QInputDialog: всегда возвращает заготовленный ответ и
    запоминает, с каким списком/текущим пунктом его вызвали."""

    answer = ("", False)
    calls = []

    @staticmethod
    def getItem(parent, title, label, items, current=0, editable=True,
                **kwargs):
        _FakeInputDialog.calls.append(
            {"title": title, "items": list(items), "current": current}
        )
        return _FakeInputDialog.answer


@pytest.fixture
def panel(qapp, monkeypatch):
    monkeypatch.setattr(admin_mod, "get_db_worker", _SyncWorker)
    monkeypatch.setattr(admin_mod, "QInputDialog", _FakeInputDialog)
    # Вкладка «Отчёты» (этап 5) ходит в БД через свой модуль — глушим
    # тем же двойником и пустыми данными, чтобы её инициализация не
    # трогала реальную БД (урок Д-27)
    monkeypatch.setattr(reports_tab_mod, "get_db_worker", _SyncWorker)
    monkeypatch.setattr(admin_mod.StudentDB, "get_all_students",
                        lambda self: [dict(r) for r in ROWS])
    saved_classes = []
    monkeypatch.setattr(admin_mod.StudentDB, "update_student_class",
                        lambda self, sid, klass:
                            saved_classes.append((sid, klass)))
    monkeypatch.setattr(admin_mod.StudentDB, "get_report_students",
                        lambda self: [])
    monkeypatch.setattr(admin_mod.StudentDB, "get_report_subjects",
                        lambda self: [])
    monkeypatch.setattr(admin_mod.StudentDB, "get_report_rows",
                        lambda self, *args, **kwargs: [])
    monkeypatch.setattr(admin_mod.StudentDB, "get_report_summary",
                        lambda self, *args, **kwargs: dict(EMPTY_SUMMARY))
    _FakeInputDialog.calls = []
    _FakeInputDialog.answer = ("", False)

    p = AdminPanel()
    qapp.processEvents()   # отложенный тик воркера: reload загрузил строки
    yield p, saved_classes
    p.deleteLater()


def _select_row(panel: AdminPanel, row: int):
    panel.table.setCurrentIndex(panel.model.index(row, 0))


class TestColumns:
    def test_columns_layout(self, panel):
        p, _ = panel
        assert COLUMNS == ["Ученик", "Класс", "Диктантов", "Ошибок",
                           "Не решено", "Ср. оценка", "Незавершённых",
                           "Последний сеанс"]

    def test_display_roles(self, panel):
        p, _ = panel
        m = p.model
        assert m.data(m.index(0, 0)) == "Ученик 1"
        assert m.data(m.index(0, 1)) == "—"      # класс не задан
        assert m.data(m.index(1, 1)) == "5"      # класс 5
        assert m.data(m.index(0, 3)) == "3"      # ошибок
        assert m.data(m.index(0, 4)) == "1"      # не решено за 3 попытки
        assert m.data(m.index(0, 5)) == "4.5"    # средняя оценка
        assert m.data(m.index(0, 6)) == "1"      # незавершённых
        assert m.data(m.index(1, 6)) == "0"
        assert m.data(m.index(0, 7)) == "2026-12-05"

    def test_header_data(self, panel):
        p, _ = panel
        assert p.model.headerData(1, Qt.Orientation.Horizontal) == "Класс"
        assert p.model.headerData(4, Qt.Orientation.Horizontal) == "Не решено"
        assert p.model.headerData(6, Qt.Orientation.Horizontal) == \
            "Незавершённых"

    def test_attention_colors(self, panel):
        p, _ = panel
        m = p.model
        # не решено > 0 — красный; 0 — приглушённый
        assert m.data(m.index(0, 4), Qt.ItemDataRole.ForegroundRole).color() == RED
        assert m.data(m.index(1, 4), Qt.ItemDataRole.ForegroundRole).color() == MUTED
        # незавершённые > 0 — жёлтый (мягче ошибок); 0 — приглушённый
        assert m.data(m.index(0, 6), Qt.ItemDataRole.ForegroundRole).color() == YELLOW
        assert m.data(m.index(1, 6), Qt.ItemDataRole.ForegroundRole).color() == MUTED

    def test_table_accessible_name(self, panel):
        # NVDA: таблица представлена понятным именем
        p, _ = panel
        assert p.table.accessibleName() == "Список учеников с результатами"


class TestEditClass:
    def test_no_selection_shows_hint(self, panel):
        p, _ = panel
        p.table.clearSelection()
        p._edit_selected_class()
        assert "Выберите ученика" in p.status_label.text()

    def test_saves_selected_class(self, panel, qapp):
        p, saved = panel
        _select_row(p, 1)                     # «Ученик 2», текущий класс 5
        _FakeInputDialog.answer = ("7", True)
        p._edit_selected_class()
        # тик 1: класс записан, подтверждение показано; тик 2: список
        # перезагружен в фоне (статусы сменяются озвученной цепочкой)
        qapp.processEvents()
        qapp.processEvents()
        assert saved == [("Ученик 2", 7)]
        assert "Данные обновлены" in p.status_label.text()
        assert p.model._rows[1]["student_id"] == "Ученик 2"

    def test_current_class_preselected(self, panel):
        p, _ = panel
        _select_row(p, 1)                     # класс 5 — выделен в списке
        p._edit_selected_class()
        call = _FakeInputDialog.calls[-1]
        assert call["items"][0] == "не задан"
        assert call["items"][-1] == "11"
        assert call["items"][call["current"]] == "5"

    def test_not_set_class_preselected(self, panel):
        p, _ = panel
        _select_row(p, 0)                     # класс NULL → «не задан»
        p._edit_selected_class()
        call = _FakeInputDialog.calls[-1]
        assert call["items"][call["current"]] == "не задан"

    def test_clear_class_to_none(self, panel, qapp):
        p, saved = panel
        _select_row(p, 1)
        _FakeInputDialog.answer = ("не задан", True)
        p._edit_selected_class()
        qapp.processEvents()
        assert saved == [("Ученик 2", None)]

    def test_cancel_changes_nothing(self, panel):
        p, saved = panel
        _select_row(p, 1)
        _FakeInputDialog.answer = ("7", False)   # Esc/«отмена»
        p._edit_selected_class()
        assert saved == []


# ── Импорт материалов (этап 4, ТЗ §3) ──────────────────────────────

def _write_materials_workbook(path, rows, header=True):
    """Небольшая книга материалов для теста импорта."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    if header:
        ws.append(["Класс", "Предмет", "Тема", "Тип", "Текст", "Ответы"])
    for row in rows:
        ws.append(list(row))
    wb.save(path)


class _FakeFileDialog:
    """Двойник QFileDialog: отдат заготовленный путь."""

    answer = ("", "")

    @staticmethod
    def getOpenFileName(parent, title, directory, filter):
        return _FakeFileDialog.answer


class TestImportMaterials:
    @pytest.fixture
    def import_panel(self, panel, monkeypatch, tmp_path):
        """Панель с подменённым файловым диалогом, загрузчиком БД и
        окном отчёта (exec не блокирует прогон, аргументы собираются).

        Собирает переданные в import_content_items строки и возвращает
        заготовленные счётчики (2 новых, 1 обновлено).
        """
        p, _ = panel
        import_calls = []

        def _fake_import(self, items):
            import_calls.append(items)
            return (2, 1)

        monkeypatch.setattr(admin_mod, "QFileDialog", _FakeFileDialog)
        monkeypatch.setattr(admin_mod.StudentDB, "import_content_items",
                            _fake_import)

        reports = []

        class _FakeReportDialog:
            exec_count = 0

            def exec(self):
                type(self).exec_count += 1

        fake_dialog = _FakeReportDialog()

        def _fake_make(parent, ins, upd, rej):
            reports.append((ins, upd, rej))
            return fake_dialog

        monkeypatch.setattr(admin_mod, "_make_import_report_dialog",
                            _fake_make)
        return p, import_calls, reports, fake_dialog

    def test_button_present(self, import_panel):
        p, *_ = import_panel
        btn = p.findChild(QPushButton, "importButton")
        assert btn is not None
        assert "Импорт материалов" in btn.text()

    def test_cancel_file_dialog_changes_nothing(self, import_panel):
        p, calls, reports, _ = import_panel
        _FakeFileDialog.answer = ("", "")
        p._import_materials()
        assert calls == [] and reports == []

    def test_file_level_error_shown_in_russian(self, import_panel,
                                               tmp_path, monkeypatch):
        """Не-.xlsx файл — понятное сообщение, загрузки нет (ТЗ §3)."""
        p, calls, reports, _ = import_panel
        bad = tmp_path / "материалы.csv"
        bad.write_text("Класс;Предмет", encoding="utf-8")
        _FakeFileDialog.answer = (str(bad), "")
        warnings = []
        monkeypatch.setattr(admin_mod.QMessageBox, "warning",
                            lambda parent, title, text:
                                warnings.append((title, text)))
        p._import_materials()
        assert calls == [] and reports == []
        assert warnings and ".xlsx" in warnings[0][1]

    def test_empty_file_info_message(self, import_panel, tmp_path,
                                     monkeypatch):
        """Только заголовки без строк — сообщение, загрузки нет."""
        p, calls, reports, _ = import_panel
        empty = tmp_path / "пустой.xlsx"
        _write_materials_workbook(empty, [])
        _FakeFileDialog.answer = (str(empty), "")
        infos = []
        monkeypatch.setattr(admin_mod.QMessageBox, "information",
                            lambda parent, title, text:
                                infos.append(text))
        p._import_materials()
        assert calls == [] and reports == []
        assert "нет заполненных строк" in infos[0]

    def test_import_flow_counts_and_rows(self, import_panel, qapp, tmp_path):
        """Валидный файл с одной плохой строкой: 3 строки уходят в БД,
        отчёт получает счётчики (2, 1) и отклонённую строку с номером,
        статус подтверждает выполнение."""
        p, calls, reports, dialog = import_panel
        xlsx = tmp_path / "материалы.xlsx"
        _write_materials_workbook(xlsx, [
            [5, "литература", "Буратино", "вопрос",
             "Как звали папу Буратино?", "Карло"],
            [5, "литература", "Буратино", "диктант", "Мальвина", ""],
            [5, "русский язык", "Лексика", "диктант", "ёлка", ""],
            ["х", "литература", "Буратино", "вопрос", "Вопрос?", "да"],
        ])
        _FakeFileDialog.answer = (str(xlsx), "")
        p._import_materials()
        qapp.processEvents()      # отложенный тик двойника воркера
        assert len(calls) == 1
        sent = calls[0]
        assert [item["text"] for item in sent] == \
            ["Как звали папу Буратино?", "Мальвина", "ёлка"]
        assert sent[0]["answers"] == ["Карло"]
        assert sent[2]["answers"] == ["ёлка"]
        assert len(reports) == 1
        inserted, updated, rejected = reports[0]
        assert (inserted, updated) == (2, 1)
        assert len(rejected) == 1 and rejected[0].row_no == 5
        assert dialog.exec_count == 1
        assert "Импорт выполнен" in p.status_label.text()

    def test_db_error_shows_status(self, import_panel, qapp, monkeypatch,
                                   tmp_path):
        """Ошибка БД при загрузке — красный статус, отчёта нет."""
        p, calls, reports, dialog = import_panel

        def _failing_import(self, items):
            raise RuntimeError("connection refused")

        monkeypatch.setattr(admin_mod.StudentDB, "import_content_items",
                            _failing_import)
        xlsx = tmp_path / "материалы.xlsx"
        _write_materials_workbook(
            xlsx, [[5, "литература", "Тема", "диктант", "слово", ""]])
        _FakeFileDialog.answer = (str(xlsx), "")
        p._import_materials()
        qapp.processEvents()
        assert "Ошибка импорта" in p.status_label.text()
        assert reports == [] and dialog.exec_count == 0

    def test_report_dialog_content(self, qapp):
        """Окно отчёта: счётчики одной строкой, отклонённые строки с
        номерами и причинами — прокручиваемы и копируемы (ТЗ §3)."""
        from content.parser import RowError
        from PySide6.QtWidgets import QDialog, QLabel, QPlainTextEdit

        dialog = admin_mod._make_import_report_dialog(
            None, 2, 1,
            [RowError(5, "класс должен быть целым числом от 1 до 11")])
        label = dialog.findChild(QLabel)
        assert "Загружено 2 строк, обновлено 1, отклонено 1" \
            in label.text()
        text = dialog.findChild(QPlainTextEdit)
        assert text is not None and text.isReadOnly()
        assert text.accessibleName() == "Отклонённые строки"
        assert text.toPlainText() == (
            "Строка 5: класс должен быть целым числом от 1 до 11")
        assert isinstance(dialog, QDialog)

    def test_report_dialog_without_errors(self, qapp):
        """Чистый импорт: без списка отклонённых, но с пояснением."""
        from PySide6.QtWidgets import QLabel, QPlainTextEdit

        dialog = admin_mod._make_import_report_dialog(None, 6, 0, [])
        assert dialog.findChild(QPlainTextEdit) is None
        label = dialog.findChild(QLabel)
        assert "отклонено 0" in label.text()
