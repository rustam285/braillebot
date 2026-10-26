"""
database/db_worker.py

Тонкий асинхронный слой над БД (T-17): задачи выполняются по порядке
в фоновом QThread из queue.Queue, результат возвращается в GUI-поток
сигналами. Синхронные запросы к PostgreSQL из GUI-потока замораживали
окно на 5-20 секунд при недоступной БД (находки B-1/B-5 аудита).

Использование (submit вызывается из GUI-потока):
    task = get_db_worker().submit(lambda: db.get_all_students())
    task.done.connect(on_result)      # on_result(result)
    task.failed.connect(on_error)     # on_error(str)

Ошибка любой задачи логируется здесь же, поэтому submit без подписок —
безопасный fire-and-forget (так сохраняются результаты диктантов).
Соединениями и транзакциями управляет StudentDB через контекстные
менеджеры connection.py: составная операция выполняется одной задачей
на одном соединении в одной транзакции.
"""

from __future__ import annotations

import queue

from PySide6.QtCore import QObject, QThread, Signal

from core.logger import setup_logger

logger = setup_logger(__name__)

# Маркер остановки потока: кладётся в очередь методом shutdown()
_STOP = object()


class DbTask(QObject):
    """Одна отправленная задача. Сигналы доставляются в GUI-поток
    (queued connection: объект создан в нём)."""

    done = Signal(object)   # результат fn() (None, если ничего не вернула)
    failed = Signal(str)    # текст исключения


class _WorkerThread(QThread):
    """Исполняет задачи из очереди строго по порядку отправки (FIFO)."""

    def __init__(self, tasks: queue.Queue, parent=None):
        super().__init__(parent)
        self._tasks = tasks

    def run(self):
        while True:
            item = self._tasks.get()
            if item is _STOP:
                return
            fn, task = item
            try:
                result = fn()
            except Exception as e:
                # В сообщение попадает только исключение БД, без данных ученика
                logger.exception("Фоновая задача БД не выполнена")
                task.failed.emit(str(e) or e.__class__.__name__)
            else:
                task.done.emit(result)


class DatabaseWorker(QObject):
    """Владелец очереди задач и фонового потока."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._tasks: queue.Queue = queue.Queue()
        self._thread: _WorkerThread | None = None

    def submit(self, fn) -> DbTask:
        """Ставит callable в очередь; возвращает задачу с done/failed."""
        task = DbTask()
        self._ensure_started()
        self._tasks.put((fn, task))
        return task

    def _ensure_started(self):
        if self._thread is None:
            self._thread = _WorkerThread(self._tasks)
            self._thread.start()
            # Останов до завершения приложения: atexit закрывает пулы
            # (close_all_connections), живая задача не должна в этот
            # момент держать соединение
            from PySide6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(self.shutdown)

    def shutdown(self, wait_ms: int = 10000) -> None:
        """Останавливает поток (текущая задача дорабатывает до конца)."""
        thread, self._thread = self._thread, None
        if thread is not None:
            self._tasks.put(_STOP)
            if not thread.wait(wait_ms):
                logger.warning("Поток БД не остановился за %d мс", wait_ms)


_worker: DatabaseWorker | None = None


def get_db_worker() -> DatabaseWorker:
    """Синглтон-воркер, создаётся при первом обращении из GUI-потока."""
    global _worker
    if _worker is None:
        _worker = DatabaseWorker()
    return _worker


def shutdown_db_worker(wait_ms: int = 10000) -> None:
    """Явная остановка воркера — для аккуратного выхода из приложения."""
    global _worker
    if _worker is not None:
        _worker.shutdown(wait_ms)
