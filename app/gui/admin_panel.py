"""
gui/admin_panel.py

Панель администратора: таблица учеников, удаление, обновление.
Порт admin/panel.py (416 строк самописного рисования) на QTableView:
реальные виджеты, клавиатурная навигация и скринридеры из коробки.
"""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton,
    QTableView, QVBoxLayout, QWidget,
)

from database import StudentDB

COLUMNS = ["Ученик", "Диктантов", "Ошибок", "Ср. оценка", "Последний сеанс"]

GREEN  = QColor(46, 125, 50)
YELLOW = QColor(158, 116, 0)
RED    = QColor(198, 40, 40)
MUTED  = QColor(120, 124, 132)


def _grade_color(avg):
    if avg is None:
        return MUTED
    v = float(avg)
    return GREEN if v >= 9 else (YELLOW if v >= 7 else RED)


class StudentsModel(QAbstractTableModel):
    def __init__(self, rows: list, parent=None):
        super().__init__(parent)
        self._rows = rows

    def set_rows(self, rows: list):
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and \
           orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        st = self._rows[index.row()]
        col = index.column()

        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return str(st["student_id"])
            if col == 1:
                return str(st["total_dictations"] or 0)
            if col == 2:
                return str(st["total_errors"] or 0)
            if col == 3:
                return f"{float(st['avg_grade']):.1f}" if st["avg_grade"] else "—"
            if col == 4:
                return str(st["last_date"] or "—")

        if role == Qt.ItemDataRole.ForegroundRole:
            if col == 2:
                errors = st["total_errors"] or 0
                return QBrush(RED if errors > 0 else MUTED)
            if col == 3:
                return QBrush(_grade_color(st["avg_grade"]))
            if col in (1, 4):
                return QBrush(MUTED)

        return None


class AdminPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = StudentDB()

        self.setWindowTitle("Панель администратора — Брайль")
        self.resize(960, 640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)

        header = QHBoxLayout()
        title = QLabel("Панель администратора")
        title.setObjectName("panelTitle")
        header.addWidget(title)
        header.addStretch(1)

        self.count_label = QLabel("")
        self.count_label.setObjectName("hintLabel")
        header.addWidget(self.count_label)

        refresh = QPushButton("↻ Обновить")
        refresh.setToolTip("F5")
        refresh.setAutoDefault(False)
        refresh.clicked.connect(self.reload)
        header.addWidget(refresh)

        delete_btn = QPushButton("Удалить ученика")
        delete_btn.setToolTip("Delete")
        delete_btn.setAutoDefault(False)
        delete_btn.clicked.connect(self._delete_selected)
        header.addWidget(delete_btn)
        layout.addLayout(header)

        self.table = QTableView()
        self.model = StudentsModel([])
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("hintLabel")
        layout.addWidget(self.status_label)

        # Клавиатурные сокращения (как в pygame-версии)
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence("F5"), self, activated=self.reload)
        QShortcut(QKeySequence("Delete"), self, activated=self._delete_selected)

        self.reload()

    # ── Данные ────────────────────────────────────────────────────
    def reload(self):
        try:
            rows = self.db.get_all_students()
            self.model.set_rows(rows)
            self.count_label.setText(f"Учеников: {len(rows)}")
            self._status(f"Данные обновлены", ok=True)
        except Exception as e:
            self.model.set_rows([])
            self._status(f"Ошибка БД: {e}", ok=False)

    def _selected_id(self) -> str | None:
        idx = self.table.currentIndex()
        if not idx.isValid():
            return None
        return self._model_row(idx.row())

    def _model_row(self, row: int) -> str | None:
        if 0 <= row < len(self.model._rows):
            return str(self.model._rows[row]["student_id"])
        return None

    def _delete_selected(self):
        sid = self._selected_id()
        if not sid:
            self._status("Выберите ученика в таблице", ok=False)
            return

        answer = QMessageBox.question(
            self,
            "Удалить ученика?",
            f"Удалить «{sid}»?\n"
            "Все результаты диктантов будут удалены безвозвратно.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            self.db.delete_student(sid)
            self._status(f"✓ {sid} удалён", ok=True)
            self.reload()
        except Exception as e:
            self._status(f"Ошибка: {e}", ok=False)

    def _status(self, text: str, ok: bool):
        self.status_label.setText(text)
        color = "#2e7d32" if ok else "#c62828"
        self.status_label.setStyleSheet(f"color: {color};")
