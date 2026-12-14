"""
gui/reports_tab.py

Вкладка «Отчёты» админ-панели (этап 5, ТЗ Этапа 5 §1): фильтры
(ученик / класс 1–11 / предмет / период-пресет), таблица результатов
всех видов работ (UNION буквенных диктантов и тренировок заданий),
сводка по фильтру, кнопки «Частые ошибки» и «Экспорт в Excel»
(файл отчёт_ГГГГ-ММ-ДД.xlsx, openpyxl).

Панель для учителей (могут быть незрячими): всё управление с
клавиатуры, виджеты назовены для NVDA, Tab-порядок — порядок создания.
Данные собираются фоновой задачей БД-воркера (T-17): окно живо даже
при недоступной БД. SQL — database/student_db.py; сборка и агрегация —
GUI-независимый пакет reports/.
"""

from __future__ import annotations

from datetime import date as dt_date, timedelta

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QTableWidget, QTableView, QVBoxLayout, QWidget,
    QTableWidgetItem,
)

from database.db_worker import get_db_worker
from database.student_db import DICTATIONS_SUBJECT, StudentDB
from reports.builder import build_mistakes, build_report
from reports.export_xlsx import write_report_workbook
from reports.summary import format_summary

# Период-пресеты (ТЗ §1.1: пресеты минимум, произвольный интервал
# необязателен). «Текущая неделя» — с понедельника, «текущий месяц» —
# с 1-го числа (семантика школьного журнала).
PERIOD_ALL = "всё время"
PERIOD_WEEK = "текущая неделя"
PERIOD_MONTH = "текущий месяц"
PERIODS = [PERIOD_ALL, PERIOD_WEEK, PERIOD_MONTH]

FILTER_ALL = "все"

# Колонки таблицы результатов (ТЗ §1.2)
REPORT_COLUMNS = ["Дата", "Ученик", "Класс", "Предмет", "Тема",
                  "Решено (c/n)", "Оценка", "Завершён"]

GREEN = QColor(46, 125, 50)
YELLOW = QColor(158, 116, 0)
RED = QColor(198, 40, 40)
MUTED = QColor(120, 124, 132)


def _grade_color(avg):
    """Цвет оценки/средней по шкале 2..5 — пороги те же, что в
    _grade_color вкладки «Ученики» (этап 2: 4,5 зелёный, 3,5 жёлтый)."""
    if avg is None:
        return MUTED
    v = float(avg)
    return GREEN if v >= 4.5 else (YELLOW if v >= 3.5 else RED)


class ReportModel(QAbstractTableModel):
    """Строки get_report_rows: «Решено» — «c/n» одной колонкой, класс
    NULL и NULL-оценка старых строк — «—», «Завершён» — «да»/«нет»."""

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
        return len(REPORT_COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and \
           orientation == Qt.Orientation.Horizontal:
            return REPORT_COLUMNS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self._rows[index.row()]
        col = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return str(row["date"])
            if col == 1:
                return str(row["student"])
            if col == 2:
                return str(row["class"]) if row["class"] is not None else "—"
            if col == 3:
                return str(row["subject"])
            if col == 4:
                return str(row["topic"])
            if col == 5:
                return f"{row['solved']}/{row['total']}"
            if col == 6:
                return str(row["grade"]) if row["grade"] is not None else "—"
            if col == 7:
                return "да" if row["completed"] else "нет"
        if role == Qt.ItemDataRole.ForegroundRole and col == 6:
            return QBrush(_grade_color(row["grade"]))
        return None


def _make_errors_dialog(parent, mistakes: dict) -> QDialog:
    """Окно «Частые ошибки» (ТЗ §1.4): топ слов диктантов и заданий
    с неверными попытками по текущему фильтру. Закрывается с клавиатуры
    (Esc — у QDialog по умолчанию, кнопка «Закрыть»), читается NVDA."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("Частые ошибки")
    layout = QVBoxLayout(dialog)

    words = mistakes.get("words") or []
    tasks = mistakes.get("tasks") or []

    layout.addWidget(QLabel("Слова диктантов"))
    if words:
        words_table = QTableWidget(len(words), 2, dialog)
        words_table.setHorizontalHeaderLabels(["Слово", "Повторов"])
        words_table.setAccessibleName("Ошибочные слова диктантов")
        words_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers)
        for i, (word, times) in enumerate(words):
            words_table.setItem(i, 0, QTableWidgetItem(word))
            words_table.setItem(i, 1, QTableWidgetItem(str(times)))
        words_table.resizeColumnsToContents()
        layout.addWidget(words_table)
    else:
        empty = QLabel("нет данных")
        empty.setStyleSheet("color: #787c84;")
        layout.addWidget(empty)

    layout.addWidget(QLabel("Задания с неверными попытками"))
    if tasks:
        tasks_table = QTableWidget(len(tasks), 5, dialog)
        tasks_table.setHorizontalHeaderLabels(
            ["Задание", "Последний неверный ответ", "Правильный ответ",
             "Учеников", "Раз"])
        tasks_table.setAccessibleName("Задания с неверными попытками")
        tasks_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers)
        for i, task in enumerate(tasks):
            for j, value in enumerate(
                    (task["prompt"], task["last_wrong"], task["correct"],
                     str(task["students"]), str(task["times"]))):
                tasks_table.setItem(i, j, QTableWidgetItem(value))
        tasks_table.resizeColumnsToContents()
        layout.addWidget(tasks_table)
    else:
        empty = QLabel("нет данных")
        empty.setStyleSheet("color: #787c84;")
        layout.addWidget(empty)

    close = QPushButton("Закрыть", dialog)
    close.setAutoDefault(True)
    close.clicked.connect(dialog.accept)
    layout.addWidget(close)
    dialog.resize(760, 460)
    return dialog


class ReportsTab(QWidget):
    """Вкладка «Отчёты»: фильтры → таблица + сводка; ошибки и Excel —
    кнопками. Все загрузки — фоновой задачей (T-17)."""

    def __init__(self, db: StudentDB, parent=None):
        super().__init__(parent)
        self.db = db
        self._summary: dict = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)

        # Фильтры (ТЗ §1.1): комбо-боксы, все доступны Tab-ом
        filters = QHBoxLayout()
        self.student_combo = QComboBox()
        self.student_combo.setAccessibleName("Фильтр: ученик")
        self.student_combo.addItem(FILTER_ALL)
        filters.addWidget(self.student_combo)

        self.class_combo = QComboBox()
        self.class_combo.setAccessibleName("Фильтр: класс")
        self.class_combo.addItem(FILTER_ALL)
        self.class_combo.addItems(str(n) for n in range(1, 12))
        filters.addWidget(self.class_combo)

        self.subject_combo = QComboBox()
        self.subject_combo.setAccessibleName("Фильтр: предмет")
        filters.addWidget(self.subject_combo)

        self.period_combo = QComboBox()
        self.period_combo.setAccessibleName("Фильтр: период")
        self.period_combo.addItems(PERIODS)
        filters.addWidget(self.period_combo)

        refresh = QPushButton("↻ Обновить")
        refresh.setToolTip("Перечитать списки фильтров и отчёт")
        refresh.setAutoDefault(False)
        refresh.clicked.connect(self.reload)
        filters.addWidget(refresh)
        filters.addStretch(1)
        layout.addLayout(filters)

        # Смена любого фильтра перестраивает отчёт; перезаполнение
        # списков (_refill) гасит сигналы — выбор пользователя не
        # запускает лишних перезагрузок
        for combo in (self.student_combo, self.class_combo,
                      self.subject_combo, self.period_combo):
            combo.currentIndexChanged.connect(
                lambda _i: self._filter_changed())

        self.table = QTableView()
        self.table.setAccessibleName("Отчёты: таблица результатов")
        self.model = ReportModel([])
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

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("hintLabel")
        self.summary_label.setAccessibleName("Сводка по фильтру")
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        buttons = QHBoxLayout()
        mistakes_btn = QPushButton("Частые ошибки")
        mistakes_btn.setToolTip("Топ-20 ошибок текущего фильтра")
        mistakes_btn.setAutoDefault(False)
        mistakes_btn.clicked.connect(self._show_mistakes)
        buttons.addWidget(mistakes_btn)

        export_btn = QPushButton("Экспорт в Excel")
        export_btn.setToolTip("Выгрузить отчёт в .xlsx")
        export_btn.setAutoDefault(False)
        export_btn.clicked.connect(self._export)
        buttons.addWidget(export_btn)
        buttons.addStretch(1)
        self.status_label = QLabel("")
        self.status_label.setObjectName("hintLabel")
        buttons.addWidget(self.status_label)
        layout.addLayout(buttons)

        self.reload()

    # ── Данные ────────────────────────────────────────────────────
    def reload(self):
        """Полная перезагрузка: списки фильтров + отчёт по текущему
        фильтру (одна фоновая задача — T-17)."""
        self._status("Загрузка…", ok=True)
        args = self._filter_args()
        task = get_db_worker().submit(
            lambda: {
                "students": self.db.get_report_students(),
                "subjects": self.db.get_report_subjects(),
                "report": build_report(self.db, *args),
            }
        )
        task.done.connect(self._on_loaded)
        task.failed.connect(self._on_load_failed)

    def _on_loaded(self, data):
        # перечитываем списки фильтров, сохраняя выбор (если ещё актуален)
        self._refill(self.student_combo,
                     [FILTER_ALL] + list(data["students"]))
        self._refill(self.subject_combo,
                     [FILTER_ALL, DICTATIONS_SUBJECT] + list(data["subjects"]))
        self._set_report(data["report"]["rows"], data["report"]["summary"])

    @staticmethod
    def _refill(combo: QComboBox, items: list):
        """Перезаполнение без сигналов (смена значений здесь — не смена
        фильтра пользователем): выбор сохраняется, новых — пункт 0."""
        current = combo.currentText()
        combo.blockSignals(True)
        combo.clear()
        combo.addItems(items)
        index = combo.findText(current)
        combo.setCurrentIndex(index if index >= 0 else 0)
        combo.blockSignals(False)

    def _on_load_failed(self, msg):
        self._set_report([], {"works": 0, "avg_grade": None,
                              "first_solved": 0, "first_total": 0})
        self._status(f"Ошибка БД: {msg}", ok=False)

    def _set_report(self, rows, summary):
        self.model.set_rows(rows)
        self._summary = summary
        self.summary_label.setText(format_summary(summary))
        if summary["works"]:
            self._status(f"Отчёт построен: {summary['works']} работ", ok=True)
        else:
            # пустая выборка — «нет данных» в сводке, статус молчать
            # не должен тоже
            self._status("Нет данных по выбранному фильтру", ok=True)

    def _filter_changed(self):
        """Смена фильтра пользователем: перезагрузить отчёт (списки
        фильтров не трогаем)."""
        self._status("Загрузка…", ok=True)
        args = self._filter_args()
        task = get_db_worker().submit(
            lambda: build_report(self.db, *args)
        )
        task.done.connect(
            lambda report: self._set_report(report["rows"],
                                            report["summary"]))
        task.failed.connect(self._on_load_failed)

    def _filter_args(self):
        """Аргументы запросов отчёта из выбранных пунктов фильтров."""
        student = None
        if self.student_combo.currentIndex() > 0:
            student = self.student_combo.currentText()
        klass = None
        if self.class_combo.currentIndex() > 0:
            klass = int(self.class_combo.currentText())
        subject = None
        if self.subject_combo.currentIndex() > 0:
            subject = self.subject_combo.currentText()
        return student, klass, subject, self._period_start(
            self.period_combo.currentText())

    @staticmethod
    def _period_start(period_text: str):
        """Нижняя граница периода ISO-текстом (лексикографическое
        сравнение совпадает с хронологическим — инвариант Д-2)."""
        today = dt_date.today()
        if period_text == PERIOD_WEEK:
            return (today - timedelta(
                days=today.weekday())).isoformat()
        if period_text == PERIOD_MONTH:
            return today.replace(day=1).isoformat()
        return None

    # ── Частые ошибки (ТЗ §1.4) ───────────────────────────────────
    def _show_mistakes(self):
        self._status("Загрузка ошибок…", ok=True)
        task = get_db_worker().submit(
            lambda: build_mistakes(self.db, *self._filter_args())
        )
        task.done.connect(self._on_mistakes)
        task.failed.connect(
            lambda msg: self._status(f"Ошибка БД: {msg}", ok=False))

    def _on_mistakes(self, mistakes):
        words = len(mistakes.get("words") or [])
        tasks = len(mistakes.get("tasks") or [])
        self._status(f"Ошибок: слов {words}, заданий {tasks}", ok=True)
        _make_errors_dialog(self, mistakes).exec()

    # ── Экспорт в Excel (ТЗ §1.5) ──────────────────────────────────
    def _export(self):
        """Выгрузка фильтрованной таблицы + сводки + листа «Ошибки».
        Снимок данных собирается одной фоновой задачей — файл
        соответствует фильтру целиком. QFileDialog работает
        с клавиатуры и читается NVDA."""
        today = dt_date.today().strftime("%Y-%m-%d")
        path, _ = QFileDialog.getSaveFileName(
            self, "Экспорт отчёта в Excel", f"отчёт_{today}.xlsx",
            "Файлы Excel (*.xlsx);;Все файлы (*)")
        if not path:
            return                     # отмена выбора — ничего не делаем
        self._status("Подготовка файла…", ok=True)
        args = self._filter_args()

        def _snapshot():
            report = build_report(self.db, *args)
            mistakes = build_mistakes(self.db, *args)
            return report["rows"], report["summary"], mistakes

        task = get_db_worker().submit(_snapshot)
        task.done.connect(lambda data: self._write_export(path, *data))
        task.failed.connect(
            lambda msg: self._status(f"Ошибка экспорта: {msg}", ok=False))

    def _write_export(self, path, rows, summary, mistakes):
        try:
            write_report_workbook(path, rows, summary, mistakes)
        except OSError as e:
            self._status(f"Ошибка записи файла: {e}", ok=False)
            return
        self._status(f"✓ Отчёт сохранён: {path}", ok=True)

    def _status(self, text: str, ok: bool):
        self.status_label.setText(text)
        color = "#2e7d32" if ok else "#c62828"
        self.status_label.setStyleSheet(f"color: {color};")
