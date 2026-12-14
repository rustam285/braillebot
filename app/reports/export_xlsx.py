"""
reports/export_xlsx.py — выгрузка отчёта в Excel (ТЗ Этапа 5 §1.5).

Чистая функция над собранными данными (openpyxl, в зависимостях с
этапа 4): виджеты не нужны, тесты читают файл обратно openpyxl'ом.

Лист «Отчёт»: фильтрованная таблица результатов + сводка.
Лист «Ошибки»: слова буквенных диктантов и задания тренировок
с неверными попытками. Числа — числами, даты — текстом ISO
(совместимость с журналом), NULL-поля — пустой ячейкой.
"""

from openpyxl import Workbook

# Заголовки листа «Отчёт» — колонки таблицы вкладки (ТЗ §1.2);
# «Решено (c/n)» разложено на два ЧИСЛОВЫХ столбца
REPORT_COLUMNS = ["Дата", "Ученик", "Класс", "Предмет", "Тема",
                  "Решено", "Из", "Оценка", "Завершён"]


def write_report_workbook(path, rows: list[dict], summary: dict,
                          mistakes: dict) -> None:
    """Пишет .xlsx по пути path: rows — строки get_report_rows,
    summary — get_report_summary, mistakes — build_mistakes."""
    wb = Workbook()

    ws = wb.active
    ws.title = "Отчёт"
    ws.append(REPORT_COLUMNS)
    for row in rows:
        ws.append([
            row["date"],                                   # ISO-текст
            row["student"],
            row["class"] if row["class"] is not None else "",
            row["subject"], row["topic"],
            row["solved"], row["total"],                   # числа
            row["grade"] if row["grade"] is not None else "",
            "да" if row["completed"] else "нет",
        ])
    ws.append([])
    ws.append(["Сводка"])
    ws.append(["Работ", summary["works"]])
    ws.append(["Средний балл",
               summary["avg_grade"] if summary["avg_grade"] is not None
               else "нет данных"])
    if summary["first_total"]:
        share = summary["first_solved"] / summary["first_total"] * 100
        ws.append(["Решено с первой попытки", summary["first_solved"],
                   "из", summary["first_total"], f"{share:.0f} %"])
    else:
        ws.append(["Решено с первой попытки", "нет данных"])

    err = wb.create_sheet("Ошибки")
    words = mistakes.get("words") or []
    err.append(["Слова диктантов", "Повторов"])
    for word, times in words:
        err.append([word, times])
    err.append([])
    err.append(["Задание", "Последний неверный ответ",
                "Правильный ответ", "Учеников", "Раз"])
    for task in mistakes.get("tasks") or []:
        err.append([task["prompt"], task["last_wrong"], task["correct"],
                    task["students"], task["times"]])

    wb.save(str(path))
