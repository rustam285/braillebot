"""
content — материалы предметов (ТЗ Этапа 4).

Чтение Excel-шаблона (parser.parse_workbook, без Qt и БД), сбор
тренировки из строк темы (parser.build_training_tasks). Импорт в базу
делает StudentDB.import_content_items (database/student_db.py),
кнопку импорта держит админ-панель (gui/admin_panel.py).
"""

from .parser import (
    ContentFileError,
    ContentRow,
    RowError,
    build_training_tasks,
    parse_workbook,
)

__all__ = [
    "ContentFileError",
    "ContentRow",
    "RowError",
    "build_training_tasks",
    "parse_workbook",
]
