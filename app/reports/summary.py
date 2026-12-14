"""
reports/summary.py — текст сводки отчёта (ТЗ Этапа 5 §1.3).

Чистая функция без Qt/БД: один и тот же текст — на ярлыке вкладки
«Отчёты» и в тестах; пустая выборка — «нет данных», а не пустое
молчание.
"""


def format_summary(summary: dict) -> str:
    """Сводка по фильтру одной строкой: число работ, средний балл,
    доля заданий, решённых с первой попытки."""
    if not summary["works"]:
        return "нет данных"
    avg = summary["avg_grade"]
    avg_text = "—" if avg is None else f"{avg:.1f}"
    parts = [
        f"Работ: {summary['works']}",
        f"Средний балл: {avg_text}",
    ]
    if summary["first_total"]:
        share = summary["first_solved"] / summary["first_total"] * 100
        parts.append(
            f"С первой попытки: {summary['first_solved']} из "
            f"{summary['first_total']} ({share:.0f} %)"
        )
    else:
        parts.append("С первой попытки: нет данных")
    return " · ".join(parts)
