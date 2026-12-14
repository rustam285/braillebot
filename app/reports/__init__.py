"""
reports/ — отчёты для учителей (этап 5, ТЗ Этапа 5).

GUI-независимая часть вкладки «Отчёты» админ-панели:
- builder.py — сборка данных отчёта над StudentDB (вызывается фоновой
  задачей БД-воркера, T-17);
- errors.py — агрегация «Частых ошибок» единым компаратором core.answers;
- export_xlsx.py — выгрузка в Excel (openpyxl, этап 4).

Виджеты вкладки — gui/admin_panel.py; SQL — database/student_db.py.
"""
