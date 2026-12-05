"""
Этап 2 (ТЗ §3): столбцы «Класс», «Не решено», «Незавершённых» в
админ-панели; редактирование класса ученика (1..11 / «не задан»,
клавиатурный диалог, сохранение в БД, отмена без изменений).
БД-воркер подменён синхронным двойником, запросы — фиксированными
данными: реальная БД не нужна (идиома test_save_result_upsert).
Headless (offscreen).
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

import gui.admin_panel as admin_mod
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
    monkeypatch.setattr(admin_mod.StudentDB, "get_all_students",
                        lambda self: [dict(r) for r in ROWS])
    saved_classes = []
    monkeypatch.setattr(admin_mod.StudentDB, "update_student_class",
                        lambda self, sid, klass:
                            saved_classes.append((sid, klass)))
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
