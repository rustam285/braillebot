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
import audio.backend as _backend
_backend._ensure_stream = lambda: None          # no-op: без PortAudio (Д-20)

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
    #     в Qt Enter без default-кнопки ничего не делал — отчёт пользователя).
    #     После этапа 1: кнопка 1 — Цифровая клавиатура, матрица — кнопка 4
    #     (меню перегруппировано, сдвиг зафиксирован в TESTING.md)
    from PySide6.QtWidgets import QPushButton
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    KP = Qt.KeyboardModifier.KeypadModifier
    buttons = w.menu_page.findChildren(QPushButton)
    buttons[0].setFocus()
    w.menu_page.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier, "\r"))
    check("Enter на кнопке 1 открывает тренажёр",
          w.stack.currentWidget() is w.trainer_page)
    w.navigate("menu")
    buttons[3].setFocus()
    w.menu_page.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier, "\r"))
    check("Enter на кнопке 4 открывает матрицу (сдвиг меню, этап 1)",
          w.stack.currentWidget() is w.arduino_page)
    w.navigate("menu")

    # 2. Свободный набор: буква Б = точки 1+2 (kp_7 + kp_4)
    tp = w.trainer_page
    w.navigate("trainer", mode="free")
    for key, text in [(Qt.Key.Key_7, "7"), (Qt.Key.Key_4, "4")]:
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, text)
        tp.keyPressEvent(ev)
    check("pin точек 1+2 = 11 (Б)", tp.input.pin == 11)

    # 2b. Превью по Numpad Enter: точки остаются подсвеченными
    #     (ученик ещё смотрит комбинацию), pin не меняется
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Enter, KP, "\r")
    tp.keyPressEvent(ev)
    check("превью (kp_enter) не сбрасывает pin", tp.input.pin == 11)
    check("превью (kp_enter) не гасит точки",
          any(tp.dots.active_pins()))

    # добавляем букву (kp_plus) и проверяем слово; регрессия Д-19:
    # после добавления точки должны погаснуть и на экране
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    tp.keyPressEvent(ev)
    check("буква добавлена в слово", tp.word_text().upper() == "Б")
    check("точки погашены после добавления (Д-19)",
          not any(tp.dots.active_pins()))
    check("pin сброшен после добавления", tp.input.pin == 0)

    # 2c. Регрессия Д-21: цифры numpad при выключенном NumLock приходят
    #     навигационными кодами (Home/Left/…) с KeypadModifier — точки
    #     обязаны набираться и в этом состоянии
    for key in (Qt.Key.Key_Home, Qt.Key.Key_Left):   # точки 1+2 → Б
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, "")
        tp.keyPressEvent(ev)
    check("точки 1+2 при выключенном NumLock (Д-21)", tp.input.pin == 11)

    # 2d. Регрессия Д-21: Numpad − в свободном режиме ничего не делает
    #     («Отправить слово» — только в диктанте), слово остаётся
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    tp.keyPressEvent(ev)                              # вторая буква Б
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Minus, KP, "-")
    tp.keyPressEvent(ev)
    check("Numpad − в свободном наборе игнорируется (Д-21)",
          tp.word_text().upper() == "ББ")
    check("подсказка без «отправить слово» в свободном наборе (Д-21)",
          "отправить слово" not in tp.hint_label.text())

    # 2e. Не-буква при добавлении (точки 3+6 = pin 100100 вне таблицы):
    #     озвученная ошибка, точки сброшены, слово не тронуто
    for key, text in [(Qt.Key.Key_1, "1"), (Qt.Key.Key_2, "2")]:
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, text)
        tp.keyPressEvent(ev)
    check("точки 3+6 дают pin 100100 (не-буква)",
          tp.input.pin == 100100)
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    tp.keyPressEvent(ev)
    check("не-буква: слово не тронуто, точки сброшены",
          tp.word_text().upper() == "ББ" and tp.input.pin == 0
          and not any(tp.dots.active_pins()))

    # 2f. Экран «Математика» (этап 1): свободный мат-набор цифр и знаков.
    #     TTS-заглушку перевешиваем на собирающую — проверки озвучки
    spoken = []
    _tts.TTSWorker.say = lambda self, text: spoken.append(text)
    mp = w.math_page
    w.navigate("math")
    check("навигация на экран «Математика»",
          w.stack.currentWidget() is mp)
    # цифра 2 = точки 1+2 (kp_7 + kp_4) → мат-режим, не буква «Б»
    for key, text in [(Qt.Key.Key_7, "7"), (Qt.Key.Key_4, "4")]:
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, text)
        mp.keyPressEvent(ev)
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    mp.keyPressEvent(ev)
    check("мат-набор: цифра 2 добавлена", mp.text() == "2")
    check("мат-набор: каждый символ озвучен («два»)",
          spoken == ["два"])
    check("мат-набор: точки погашены после добавления (Д-19)",
          not any(mp.dots.active_pins()) and mp.input.pin == 0)
    # знак «+» = точки 2,3,5 (kp_4 + kp_1 + kp_5)
    for key, text in [(Qt.Key.Key_4, "4"), (Qt.Key.Key_1, "1"),
                      (Qt.Key.Key_5, "5")]:
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, text)
        mp.keyPressEvent(ev)
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    mp.keyPressEvent(ev)
    check("мат-набор: знак «+» добавлен", mp.text() == "2+")
    check("мат-набор: озвучка знака («плюс»)",
          spoken == ["два", "плюс"])
    # «.» читает набранное: число цифрами (SAPI озвучит как слово),
    # знаки — словами из мат-таблицы
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Period, KP, ".")
    mp.keyPressEvent(ev)
    check("мат-набор: прослушивание набранного («2 плюс»)",
          spoken[-1] == "2 плюс")
    # пустой набор при добавлении — не пробел (решение этапа 0):
    # озвученная подсказка, ничего не добавляется
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    mp.keyPressEvent(ev)
    check("мат-набор: пустой набор — подсказка «Наберите точки»",
          spoken[-1] == "Наберите точки" and mp.text() == "2+")
    # не-буква мат-режима: точки 1+3 («К» в буквенном) — ошибка озвучена,
    # набор не тронут, точки сброшены (ТЗ Этапа 1 §5.5)
    for key, text in [(Qt.Key.Key_7, "7"), (Qt.Key.Key_1, "1")]:
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, text)
        mp.keyPressEvent(ev)
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    mp.keyPressEvent(ev)
    check("мат-набор: не-буква — ошибка, точки сброшены",
          spoken[-1] == "Неправильно набрана буква" and mp.text() == "2+"
          and mp.input.pin == 0 and not any(mp.dots.active_pins()))
    # Backspace удаляет последний символ
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace,
                   Qt.KeyboardModifier.NoModifier, "")
    mp.keyPressEvent(ev)
    check("мат-набор: Backspace удалил последний символ", mp.text() == "2")
    # Д-21: точки при выключенном NumLock (Home+KP / Left+KP)
    for key in (Qt.Key.Key_Home, Qt.Key.Key_Left):
        ev = QKeyEvent(QEvent.Type.KeyPress, key, KP, "")
        mp.keyPressEvent(ev)
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Plus, KP, "+")
    mp.keyPressEvent(ev)
    check("мат-набор: точки при выключенном NumLock (Д-21)",
          mp.text() == "22")
    w.navigate("menu")
    check("возврат в меню с экрана «Математика»",
          w.stack.currentWidget() is w.menu_page)

    # 3. Диктант: ввод кода ученика → запись в БД
    tp._switch_mode()                       # space: свободный → диктант
    check("экран ввода кода", tp.waiting_for_student_id)
    tp.id_edit.setText(TEST_STUDENT)
    tp._confirm_student_id()
    # Старт диктанта асинхронный (T-17): dictation_module появляется
    # по сигналу done от БД-воркера — ждём, прокачивая цикл событий
    check("режим диктанта активен",
          _wait(app, lambda: tp.dictation_module is not None))
    check("подсказка про «отправить слово» в диктанте (Д-21)",
          "отправить слово" in tp.hint_label.text())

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

    # 3b. Регрессии этапа 2 (ТЗ §1): «.» в диктанте повторяет диктуемое
    #     слово; до первого слова — озвученная подсказка, а не молчание;
    #     «стоп» без единого ответа (n=0) — результат НЕ сохраняется,
    #     диктант остаётся доступным сегодня
    spoken_tts = []
    _tts.TTSWorker.say = lambda self, text: spoken_tts.append(text)
    tp._listen_word()
    check("«.» до первого слова озвучивает подсказку",
          spoken_tts == ["Слово ещё не прозвучало"])
    tp.dictation_module.check_word("стоп")
    cur.execute(
        "SELECT COUNT(*) FROM dictation_results WHERE student_id = %s",
        (TEST_STUDENT,))
    check("«стоп» при n=0 не сохраняет результат (ТЗ §1)",
          cur.fetchone()[0] == 0)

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
