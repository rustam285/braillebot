"""
T-17: БД вынесена из GUI-потока — задачи идут через DatabaseWorker
(QThread + queue.Queue, сигналы done/failed).

Главный тест: искусственная латентность time.sleep(3) на вызове
execute — между submit и done цикл событий продолжает обрабатывать
QTimer, т.е. GUI-поток не блокируется даже «зависшим» запросом.
"""

import os
import time
from unittest.mock import MagicMock

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

import database.student_db as student_db_mod
from database.db_worker import DatabaseWorker, shutdown_db_worker


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _stop_singleton_worker():
    # Не оставляем фоновый поток синглтона жить между тестами
    yield
    shutdown_db_worker(wait_ms=1000)


def _wait(qapp, condition, timeout_s: float = 15.0) -> bool:
    """Крутит цикл событий, пока condition() не станет истинным."""
    start = time.monotonic()
    while not condition():
        if time.monotonic() - start > timeout_s:
            return False
        qapp.processEvents()
    return True


def _slow_db_connection(delay: float) -> MagicMock:
    """Фейк соединения для monkeypatch: каждый запрос «выполняется»
    delay секунд. Никакого SQL здесь нет — только задержка (T-17)."""
    conn = MagicMock()
    conn.__enter__.return_value = conn   # «with ... as conn» даёт тот же объект
    cur = conn.cursor.return_value.__enter__.return_value
    cur.execute = MagicMock(side_effect=lambda *a, **k: time.sleep(delay))
    cur.fetchone = MagicMock(return_value=(1,))
    return conn


def test_slow_execute_keeps_gui_thread_responsive(qapp, monkeypatch):
    """time.sleep(3) на execute: submit не блокирует GUI, done приходит
    через >= 3 с, всё это время тикает QTimer (цикл событий жив)."""
    monkeypatch.setattr(
        student_db_mod, "DatabaseConnection", lambda: _slow_db_connection(3.0)
    )
    db = student_db_mod.StudentDB()

    worker = DatabaseWorker()
    try:
        ticks = []
        timer = QTimer()
        timer.setInterval(100)
        timer.timeout.connect(lambda: ticks.append(time.monotonic()))
        timer.start()

        events = []
        task = worker.submit(lambda: db.ensure_student("Тест"))
        task.done.connect(lambda r: events.append(("done", r)))
        task.failed.connect(lambda msg: events.append(("failed", msg)))

        start = time.monotonic()
        assert _wait(qapp, lambda: bool(events)), "сигнал done/failed не пришёл"
        elapsed = time.monotonic() - start

        timer.stop()
        assert events[0][0] == "done", f"задача упала: {events}"
        assert elapsed >= 3.0            # задержка на execute честно отработала
        # GUI-поток не блокировался: таймер продолжал тикать всё ожидание
        # (3 с ожидания = ~30 тиков по 100 мс; 10 — запас на медленной машине)
        assert len(ticks) >= 10, f"QTimer успел тикнуть только {len(ticks)} раз"
    finally:
        worker.shutdown()


def test_failed_signal_on_exception(qapp):
    """Упавшая задача шлёт failed(str), done не вызывается."""
    worker = DatabaseWorker()
    try:
        events = []

        def _boom():
            raise RuntimeError("БД недоступна")

        task = worker.submit(_boom)
        task.done.connect(lambda r: events.append(("done", r)))
        task.failed.connect(lambda msg: events.append(("failed", msg)))

        assert _wait(qapp, lambda: bool(events))
        assert events[0][0] == "failed"
        assert "БД недоступна" in events[0][1]
    finally:
        worker.shutdown()


def test_tasks_run_in_submit_order(qapp):
    """FIFO: сохранение, отправленное раньше чтения, выполнится раньше."""
    worker = DatabaseWorker()
    try:
        order = []
        finished = []
        tasks = [
            worker.submit(lambda i=i: order.append(i)) for i in (1, 2, 3)
        ]
        for t in tasks:
            t.done.connect(lambda _r: finished.append(True))

        assert _wait(qapp, lambda: len(finished) == 3)
        assert order == [1, 2, 3]
    finally:
        worker.shutdown()


# ── Тренажёр: ввод кода ученика ─────────────────────────────────────

class _SlowFakeDB:
    """БД-фейк с латентностью: ensure_student + get_student_progress."""

    def __init__(self, delay: float):
        self._delay = delay

    def ensure_student(self, code):
        time.sleep(self._delay)

    def get_student_progress(self, sid):
        time.sleep(self._delay)
        return {}


def test_student_id_start_does_not_block_and_starts_dictation(
    qapp, monkeypatch
):
    """Ввод кода: submit возвращается мгновенно, по done стартует диктант."""
    import gui.pages.trainer as trainer_mod
    import dictation.module as module_mod
    from core.session import session

    monkeypatch.setattr(trainer_mod, "play_sound", lambda *a, **k: None)
    monkeypatch.setattr(module_mod, "play_sound", lambda *a, **k: None)

    page = trainer_mod.TrainerPage(navigate=lambda *a, **k: None)
    page._hint_timer.stop()
    page.db = _SlowFakeDB(0.3)
    page._apply_mode("dictation")

    page.id_edit.setText("Ученик 7")
    start = time.monotonic()
    page._confirm_student_id()          # раньше здесь окно замирало на БД
    submit_elapsed = time.monotonic() - start
    assert submit_elapsed < 0.2, "submit обязан возвращаться мгновенно"
    assert page._start_task is not None  # и повторный Enter игнорируется
    page._confirm_student_id()

    assert _wait(qapp, lambda: page.dictation_module is not None), \
        "диктант не стартовал по сигналу done"
    assert session.student_id == "Ученик 7"
    assert page.waiting_for_student_id is False
    assert page.stack.currentIndex() == 0

    page.dictation_module.shutdown()
    page.dictation_module = None
    session.student_id = None
    session.mode = "free"


def test_stale_start_answer_is_ignored(qapp, monkeypatch):
    """Ответ БД, пришедший после ухода со страницы, игнорируется."""
    import gui.pages.trainer as trainer_mod
    import dictation.module as module_mod
    from core.session import session

    monkeypatch.setattr(trainer_mod, "play_sound", lambda *a, **k: None)
    monkeypatch.setattr(module_mod, "play_sound", lambda *a, **k: None)

    page = trainer_mod.TrainerPage(navigate=lambda *a, **k: None)
    page._hint_timer.stop()
    page.db = _SlowFakeDB(1.0)
    page._apply_mode("dictation")
    page.id_edit.setText("Ученик 8")
    page._confirm_student_id()

    # Ученик передумал и ушёл в меню до ответа БД (hideEvent делает то же)
    page._invalidate_pending_start()

    # Ждём выполнения задачи в воркере и доставки сигнала в GUI-поток
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        qapp.processEvents()
        if page.dictation_module is not None:
            break
        time.sleep(0.02)
    assert page.dictation_module is None, \
        "устаревший done не должен запускать диктант"
    assert page.waiting_for_student_id is True

    session.student_id = None
    session.mode = "free"
