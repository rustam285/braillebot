"""
verify_gui_offscreen.py — интеграционная проверка GUI без экрана и звука.

Прогоняет ключевой пользовательский путь на стендовой БД:
навигация по страницам → свободный набор (буква Б по точкам 1+2) →
переход в диктант → ввод кода ученика → проверка записи в БД →
админ-панель (чтение списка) → очистка тестовых данных.

Звуки и TTS подменяются заглушками, окно создаётся на offscreen-платформе.
Запуск:  python verify_gui_offscreen.py   (из папки app)
"""

import os
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ── Глушим звук и речь до создания любых виджетов ──────────────────
import queue as _q

import audio.backend as _backend
_backend._ensure_worker = lambda: None          # no-op: без потока и PortAudio
_NOISE_QUEUE = _q.Queue()

import speech.tts as _tts
_tts.TTSWorker.say = lambda self, text: None    # без pyttsx3-процессов

from PySide6.QtWidgets import QApplication

TEST_STUDENT = "Автопроверка-GUI"

# Ожидание фоновых задач БД-воркера (T-17): локальная база отвечает за
# доли секунды, запас — на холодный старт pools/psycopg2
_DB_WAIT_S = 15.0


def _wait(app, condition) -> bool:
    """Крутит цикл событий, пока condition() не станет истинным (идиома
    tests/test_db_worker.py: сигналы done приходят только в GUI-поток)."""
    import time as _time
    start = _time.monotonic()
    while not condition():
        if _time.monotonic() - start > _DB_WAIT_S:
            return False
        app.processEvents()
        _time.sleep(0.02)
    return True


def main() -> int:
    app = QApplication([])
    from gui.theme import apply_theme
    assert apply_theme(app), "material-тема не применилась"

    from gui.main_window import MainWindow
    w = MainWindow()
    failures = []

    def check(name, cond):
        print(f"   {'[OK]  ' if cond else '[FAIL]'} {name}")
        if not cond:
            failures.append(name)

    # 1. Навигация: меню → тренажёр → arduino → меню
    w.navigate("trainer", mode="free")
    check("навигация в тренажёр", w.stack.currentWidget() is w.trainer_page)
    w.navigate("arduino")
    check("навигация на матрицу герконов",
          w.stack.currentWidget() is w.arduino_page)
    w.navigate("menu")
    check("возврат в меню", w.stack.currentWidget() is w.menu_page)

    # 1b. Enter активирует сфокусированную кнопку меню (регрессия:
    #     в Qt Enter без default-кнопки ничего не делал — отчёт пользователя)
    from PySide6.QtWidgets import QPushButton
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    KP = Qt.KeyboardModifier.KeypadModifier
    buttons = w.menu_page.findChildren(QPushButton)
    buttons[0].setFocus()
    w.menu_page.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier, "\r"))
    check("Enter на кнопке 1 открывает матрицу",
          w.stack.currentWidget() is w.arduino_page)
    w.navigate("menu")

    # 2. Свободный набор: буква Б = точки 1+2 (kp_7 + kp_4)
    tp = w.trainer_page
    w.navigate("trainer", mode="free")
    for key, text in [(Qt.Key.Key_7, "7"), (Qt.Key.Key_4, "4")]:
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, text)
        tp.keyPressEvent(ev)
    check("pin точек 1+2 = 11 (Б)", tp.input.pin == 11)
    # добавляем букву (kp_plus) и проверяем слово
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    tp.keyPressEvent(ev)
    check("буква добавлена в слово", tp.word_text().upper() == "Б")

    # 3. Диктант: ввод кода ученика → запись в БД
    tp._switch_mode()                       # space: свободный → диктант
    check("экран ввода кода", tp.waiting_for_student_id)
    tp.id_edit.setText(TEST_STUDENT)
    tp._confirm_student_id()
    # Старт диктанта асинхронный (T-17): dictation_module появляется
    # по сигналу done от БД-воркера — ждём, прокачивая цикл событий
    check("режим диктанта активен",
          _wait(app, lambda: tp.dictation_module is not None))

    import psycopg2
    from config import config
    conn = psycopg2.connect(config.DATABASE_URL)
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM students WHERE student_id = %s", (TEST_STUDENT,))
    check("ученик записан в БД", cur.fetchone() is not None)

    # запланированные шаги диктанта: QTimer в offscreen-цикле сам не
    # тикает вне exec(), но цепочка построена — очередь валидна
    check("dictation_queue построен",
          tp.dictation_module.dictation_queue is not None)

    # 4. Админ-панель читает список из БД (reload асинхронный — T-17)
    from gui.admin_panel import AdminPanel
    panel = AdminPanel()
    _wait(app, lambda: panel.model._rows)   # done → set_rows
    rows = panel.model._rows
    check(f"админ-панель видит учеников ({len(rows)})", len(rows) >= 1)
    check("тестовый ученик в списке",
          any(r["student_id"] == TEST_STUDENT for r in rows))

    # 5. Очистка тестовых данных (каскадом уйдут результаты)
    cur.execute("DELETE FROM students WHERE student_id = %s", (TEST_STUDENT,))
    conn.commit()
    cur.close()
    conn.close()
    print("   [OK]  тестовый ученик удалён из БД")

    # Аккуратная остановка БД-воркера (иначе QThread уничтожается живым)
    from database.db_worker import shutdown_db_worker
    shutdown_db_worker()

    print()
    if failures:
        print(f"ПРОВАЛЕНО: {failures}")
        return 1
    print("ВСЕ ПРОВЕРКИ ПРОЙДЕНЫ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
