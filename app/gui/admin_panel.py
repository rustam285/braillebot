"""
gui/admin_panel.py

Панель администратора: таблица учеников, удаление, обновление.
Порт admin/panel.py (416 строк самописного рисования) на QTableView:
реальные виджеты, клавиатурная навигация и скринридеры из коробки.

Этап 4 (ТЗ §3): кнопка «Импорт материалов (Excel)» — учитель без
программиста наполняет систему диктантами и вопросами по предметам
(шаблон templates/шаблон_материалов.xlsx); отчёт импорта показывает
«Загружено N строк, обновлено M, отклонено K» и список отклонённых
строк с номерами и причинами. Панель для зрячих: озвучки нет, но все
тексты точные и на русском, навигация — с клавиатуры, читается NVDA.
"""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QHeaderView, QInputDialog, QLabel,
    QMessageBox, QPlainTextEdit, QPushButton, QTabWidget, QTableView,
    QVBoxLayout, QWidget,
)

from content.parser import ContentFileError, parse_workbook
from database import StudentDB
from database.db_worker import get_db_worker
from .reports_tab import ReportsTab


def _make_import_report_dialog(parent, inserted: int, updated: int,
                               rejected) -> QDialog:
    """Отчёт импорта материалов (ТЗ Этапа 4 §3): счётчики и список
    отклонённых строк — прокручиваемый и копируемый в буфер
    (QPlainTextEdit, только чтение; выделение и Ctrl+C доступны)."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Импорт материалов")
    layout = QVBoxLayout(dialog)
    counts = QLabel(
        f"Загружено {inserted} строк, обновлено {updated}, "
        f"отклонено {len(rejected)}"
    )
    counts.setWordWrap(True)
    layout.addWidget(counts)
    if rejected:
        text = QPlainTextEdit(dialog)
        text.setReadOnly(True)
        text.setAccessibleName("Отклонённые строки")
        text.setPlainText("\n".join(
            f"Строка {err.row_no}: {err.reason}" for err in rejected
        ))
        layout.addWidget(text, 1)
        dialog.resize(560, 380)
    else:
        note = QLabel("Ошибок нет: все строки файла загружены.")
        note.setWordWrap(True)
        layout.addWidget(note)
        dialog.resize(420, 150)
    close = QPushButton("Закрыть", dialog)
    close.setAutoDefault(True)
    close.clicked.connect(dialog.accept)
    layout.addWidget(close)
    return dialog

# Классы школьные: 1..11 («не задан» — NULL в БД)
CLASS_ITEMS = ["не задан"] + [str(n) for n in range(1, 12)]

COLUMNS = ["Ученик", "Класс", "Диктантов", "Ошибок", "Не решено",
           "Ср. оценка", "Незавершённых", "Последний сеанс"]

GREEN  = QColor(46, 125, 50)
YELLOW = QColor(158, 116, 0)
RED    = QColor(198, 40, 40)
MUTED  = QColor(120, 124, 132)


def _grade_color(avg):
    if avg is None:
        return MUTED
    v = float(avg)
    # Шкала 2..5 (этап 2): 4,5+ — зелёный, 3,5+ — жёлтый (пересчёт
    # бывших порогов 9/7 десятибалльной шкалы)
    return GREEN if v >= 4.5 else (YELLOW if v >= 3.5 else RED)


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
                # класс 1..11; NULL — «не задан»
                return str(st["class"]) if st.get("class") else "—"
            if col == 2:
                return str(st["total_dictations"] or 0)
            if col == 3:
                return str(st["total_errors"] or 0)
            if col == 4:
                # Этап 2: слова, не решённые за 3 попытки
                return str(st.get("total_unsolved") or 0)
            if col == 5:
                return f"{float(st['avg_grade']):.1f}" if st["avg_grade"] else "—"
            if col == 6:
                # Этап 2: диктанты, завершённые досрочно («стоп»)
                return str(st.get("unfinished") or 0)
            if col == 7:
                return str(st["last_date"] or "—")

        if role == Qt.ItemDataRole.ForegroundRole:
            if col == 3:
                errors = st["total_errors"] or 0
                return QBrush(RED if errors > 0 else MUTED)
            if col == 4:
                unsolved = st.get("total_unsolved") or 0
                return QBrush(RED if unsolved > 0 else MUTED)
            if col == 5:
                return QBrush(_grade_color(st["avg_grade"]))
            if col == 6:
                # незавершённые — предупреждение, но мягче ошибок
                unfinished = st.get("unfinished") or 0
                return QBrush(YELLOW if unfinished > 0 else MUTED)
            if col in (2, 7):
                return QBrush(MUTED)

        return None


class AdminPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.db = StudentDB()

        self.setWindowTitle("Панель администратора — Брайль")
        self.resize(1100, 680)

        # Этап 5 (ТЗ §1): панель — вкладки «Ученики» (существующее,
        # без изменений) и «Отчёты» (новое). Вкладки переключаются
        # с клавиатуры (Ctrl+Tab), имена читаются NVDA
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        outer.addWidget(self.tabs)

        # ── Вкладка «Ученики»: прежняя компоновка ─────────────────
        students_tab = QWidget()
        layout = QVBoxLayout(students_tab)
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

        # Этап 2, ТЗ §3: класс ученика 1..11/«не задан» — правится учителем
        # здесь (голосовой выбор учеником появится на этапе 3)
        class_btn = QPushButton("Изменить класс")
        class_btn.setToolTip("F6")
        class_btn.setAutoDefault(False)
        class_btn.clicked.connect(self._edit_selected_class)
        header.addWidget(class_btn)

        # Этап 4, ТЗ §3: импорт материалов по предметам из Excel-шаблона
        import_btn = QPushButton("Импорт материалов (Excel)")
        import_btn.setObjectName("importButton")
        import_btn.setToolTip("Загрузить диктанты и вопросы из файла Excel")
        import_btn.setAutoDefault(False)
        import_btn.clicked.connect(self._import_materials)
        header.addWidget(import_btn)
        layout.addLayout(header)

        self.table = QTableView()
        self.table.setAccessibleName("Список учеников с результатами")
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

        self.tabs.addTab(students_tab, "Ученики")

        # ── Вкладка «Отчёты» (этап 5, ТЗ Этапа 5 §1) ─────────────
        self.reports_tab = ReportsTab(self.db)
        self.tabs.addTab(self.reports_tab, "Отчёты")

        # Клавиатурные сокращения (как в pygame-версии). Привязаны
        # к вкладке «Ученики»: Delete/F6 действуют на её таблицу и не
        # должны срабатывать, пока учитель на «Отчётах»
        from PySide6.QtGui import QKeySequence, QShortcut
        QShortcut(QKeySequence("F5"), students_tab, activated=self.reload,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Delete"), students_tab,
                  activated=self._delete_selected,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("F6"), students_tab,
                  activated=self._edit_selected_class,
                  context=Qt.ShortcutContext.WidgetWithChildrenShortcut)

        self.reload()

    # ── Данные ────────────────────────────────────────────────────
    def reload(self):
        # Загрузка в фоне (T-17): при недоступной БД окно остаётся живым,
        # а не замирает на connect_timeout
        self._status("Загрузка…", ok=True)
        task = get_db_worker().submit(self.db.get_all_students)
        task.done.connect(self._on_loaded)
        task.failed.connect(self._on_load_failed)

    def _on_loaded(self, rows):
        self.model.set_rows(rows)
        self.count_label.setText(f"Учеников: {len(rows)}")
        self._status(f"Данные обновлены", ok=True)

    def _on_load_failed(self, msg):
        # Трейсбек уже залогирован воркером
        self.model.set_rows([])
        self._status(f"Ошибка БД: {msg}", ok=False)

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

        # Удаление в фоне (T-17): модальное окно закрыто, БД может думать
        # секунды — статус вместо замороженного интерфейса
        self._status(f"Удаление {sid}…", ok=True)
        task = get_db_worker().submit(lambda: self.db.delete_student(sid))
        task.done.connect(lambda _r, s=sid: self._on_deleted(s))
        task.failed.connect(lambda msg: self._status(f"Ошибка: {msg}", ok=False))

    def _on_deleted(self, sid: str):
        self._status(f"✓ {sid} удалён", ok=True)
        self.reload()

    def _edit_selected_class(self):
        """Этап 2, ТЗ §3: класс выбранного ученика (1..11 или «не задан»).

        Стандартный диалог Qt доступен NVDA (accessible-имена пунктов),
        вся навигация — с клавиатуры: стрелки, Enter, Esc."""
        sid = self._selected_id()
        if not sid:
            self._status("Выберите ученика в таблице", ok=False)
            return

        row = self.model._rows[self.table.currentIndex().row()]
        current = str(row["class"]) if row.get("class") else "не задан"
        text, ok = QInputDialog.getItem(
            self,
            "Класс ученика",
            f"Класс ученика «{sid}» (1–11 или «не задан»):",
            CLASS_ITEMS,
            CLASS_ITEMS.index(current) if current in CLASS_ITEMS else 0,
            editable=False,
        )
        if not ok:
            return   # Esc/отмена — ничего не меняем

        klass = None if text == "не задан" else int(text)

        # Класс пишется в фоне (T-17): БД может думать секунды, окно живо
        self._status(f"Сохранение класса {sid}…", ok=True)
        task = get_db_worker().submit(
            lambda: self.db.update_student_class(sid, klass)
        )
        task.done.connect(lambda _r, s=sid: self._on_class_saved(s))
        task.failed.connect(lambda msg: self._status(f"Ошибка: {msg}", ok=False))

    def _on_class_saved(self, sid: str):
        self.reload()
        # подтверждение — ПОСЛЕ reload(): «Загрузка…» не затирает его,
        # а приход данных завершится «Данные обновлены»
        self._status(f"✓ Класс ученика «{sid}» сохранён", ok=True)

    # ── Импорт материалов (этап 4, ТЗ §3) ──────────────────────────
    def _import_materials(self):
        """Кнопка «Импорт материалов (Excel)»: выбор файла (QFileDialog
        работает с клавиатуры), разбор, загрузка, отчёт. Ошибки уровня
        файла — понятное русское сообщение (ТЗ §3). Повторная загрузка
        того же файла дублей не создаёт (UNIQUE-ключ обновляет ответы)."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Импорт материалов (Excel)", "",
            "Файлы Excel (*.xlsx);;Все файлы (*)")
        if not path:
            return                     # отмена выбора — ничего не делаем
        try:
            rows, rejected = parse_workbook(path)
        except ContentFileError as e:
            QMessageBox.warning(self, "Импорт материалов", str(e))
            return
        if not rows and not rejected:
            QMessageBox.information(
                self, "Импорт материалов",
                "В файле нет заполненных строк. Заполните таблицу по "
                "инструкции для учителя (шаблон_материалов.xlsx)")
            return

        self._status("Импорт материалов…", ok=True)
        items = [
            {"class": r.klass, "subject": r.subject, "topic": r.topic,
             "kind": r.kind, "text": r.text, "answers": list(r.answers)}
            for r in rows
        ]
        # Загрузка в фоне (T-17): БД может думать секунды — окно живо;
        # счётчики приходят сигналом done и попадают в отчёт
        task = get_db_worker().submit(
            lambda: self.db.import_content_items(items)
        )
        task.done.connect(
            lambda counts: self._on_import_done(counts[0], counts[1], rejected)
        )
        task.failed.connect(
            lambda msg: self._status(f"Ошибка импорта: {msg}", ok=False)
        )

    def _on_import_done(self, inserted: int, updated: int, rejected) -> None:
        """Загрузка отработала: статус + модальный отчёт со счётчиками и
        списком отклонённых строк (номер строки Excel и причина)."""
        self._status(
            f"Импорт выполнен: новых {inserted}, обновлено {updated}, "
            f"отклонено {len(rejected)}", ok=True
        )
        _make_import_report_dialog(self, inserted, updated, rejected).exec()

    def _status(self, text: str, ok: bool):
        self.status_label.setText(text)
        color = "#2e7d32" if ok else "#c62828"
        self.status_label.setStyleSheet(f"color: {color};")
