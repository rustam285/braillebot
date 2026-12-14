"""
reports/builder.py — сборка данных отчёта над StudentDB.

Вызывается фоновой задачей БД-воркера админ-панели (T-17): один вызов
готовит всё для вкладки «Отчёты»; «Частые ошибки» грузятся отдельно
(кнопка/экспорт). Чистые функции над интерфейсом StudentDB — тесты
подменяют БД двойником без PostgreSQL.
"""

from .errors import collect_task_errors


def build_report(db, student=None, klass=None, subject=None,
                 date_from=None) -> dict:
    """Таблица результатов (UNION диктантов и тренировок) + сводка по
    фильтру (ТЗ Этапа 5 §1.2-1.3)."""
    return {
        "rows": db.get_report_rows(student, klass, subject, date_from),
        "summary": db.get_report_summary(student, klass, subject,
                                         date_from),
    }


def build_mistakes(db, student=None, klass=None, subject=None,
                   date_from=None, limit: int = 20) -> dict:
    """Частые ошибки по текущему фильтру (ТЗ §1.4): слова буквенных
    диктантов + задания тренировок с неверными попытками (правильность
    попыток решает компаратор, не SQL)."""
    return {
        "words": db.get_report_dictation_mistakes(
            student, klass, subject, date_from, limit),
        "tasks": collect_task_errors(
            db.get_report_task_attempts(student, klass, subject,
                                        date_from),
            limit),
    }
