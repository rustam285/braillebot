"""
Регрессия аккуратного выхода (T-21, находка F-5 аудита): раньше в
MainWindow не было closeEvent — закрытие окна убивало daemon-процесс
TTS и очередь звуков на полуслове, serial-порт оставался открыт.
Проверяем порядок очистки и выработку gui/app.py на aboutToQuit.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import QApplication

import gui.main_window as mw
from gui.main_window import MainWindow


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


class _FakeDictation:
    def __init__(self, calls):
        self._calls = calls

    def shutdown(self):
        self._calls.append("dictation.shutdown")


class _FakeReader:
    def __init__(self, calls):
        self._calls = calls

    def close(self):
        self._calls.append("serial.close")


class _FakeTTS:
    def __init__(self, calls):
        self._calls = calls

    def stop_after_current(self):
        self._calls.append("tts.wait")


def test_close_event_cleans_up_in_order(qapp, monkeypatch):
    calls = []
    monkeypatch.setattr(mw, "stop_all", lambda: calls.append("stop_all"))

    window = MainWindow(mode="menu")
    window.trainer_page.dictation_module = _FakeDictation(calls)
    window.trainer_page.tts = _FakeTTS(calls)
    window.arduino_page.reader = _FakeReader(calls)

    window.closeEvent(QCloseEvent())

    # Диктант и звук глушатся до ожидания TTS, serial закрывается последним
    assert calls == ["dictation.shutdown", "stop_all", "tts.wait",
                     "serial.close"]
    assert window.arduino_page.reader is None


def test_close_event_without_dictation_and_serial(qapp, monkeypatch):
    """Молчаливый контекст (нет диктанта, матрица не подключена) —
    closeEvent не должен падать, фразу TTS ждём всё равно."""
    calls = []
    monkeypatch.setattr(mw, "stop_all", lambda: calls.append("stop_all"))

    window = MainWindow(mode="menu")
    window.trainer_page.tts = _FakeTTS(calls)

    window.closeEvent(QCloseEvent())

    assert calls == ["stop_all", "tts.wait"]


def test_quit_hook_stops_db_worker_before_pools(monkeypatch):
    """aboutToQuit: сначала останавливается поток БД (задача дорабатывает
    до конца), только потом закрываются пулы — иначе closeall() закрыл бы
    соединение под ногами живой задачи."""
    import gui.app as app_mod

    calls = []
    monkeypatch.setattr(
        app_mod, "shutdown_db_worker", lambda *a, **k: calls.append("worker")
    )
    monkeypatch.setattr(
        app_mod, "close_all_connections", lambda *a, **k: calls.append("pools")
    )
    app_mod._shutdown_on_quit()
    assert calls == ["worker", "pools"]
