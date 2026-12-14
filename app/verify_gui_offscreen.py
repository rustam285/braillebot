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
    #     Финальная нумерация этапа 4: 1 — Цифровая клавиатура, 4 —
    #     Предметы, 5 — Матрица герконов (сдвиги зафиксированы в TESTING.md)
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
    check("Enter на кнопке 4 открывает экран «Предметы» (этап 4)",
          w.stack.currentWidget() is w.subjects_page)
    w.navigate("menu")
    buttons[4].setFocus()
    w.menu_page.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier, "\r"))
    check("Enter на кнопке 5 открывает матрицу (финальный сдвиг меню)",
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
    #     TTS-заглушку перевешиваем на собирающую — проверки озвучки.
    #     Окно показываем: с этапа 3 вход на экран делает showEvent
    #     (озвученный выбор тренировки), а без show() QStackedWidget не
    #     посылает show-события невидимому окнам — как у живого ученика
    spoken = []
    _tts.TTSWorker.say = lambda self, text: spoken.append(text)
    mp = w.math_page
    w.show()
    w.navigate("math")
    check("навигация на экран «Математика»",
          w.stack.currentWidget() is mp)
    # Этап 3: вход на экран — озвученный выбор тренировки; спускаемся
    # к «Свободный набор» (3-й пункт) стрелками и активируем Enter
    check("вход на экран — выбор тренировки (этап 3)",
          mp.state == "choose"
          and [mp.choose_list.item(i).text() for i in range(3)]
          == ["Примеры", "Сравнение", "Свободный набор"])
    for _ in range(2):
        mp.choose_list.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Down,
            Qt.KeyboardModifier.NoModifier, ""))
    mp.choose_list.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier, "\r"))
    check("«Свободный набор» открыт из списка (стрелки + Enter)",
          mp.state == "free")
    spoken.clear()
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

    # 2g. Этап 3 (ТЗ §2-3): сквозной прогон арифметических тренировок
    #     на реальной БД — «Примеры» полностью (гейт цифрового знака,
    #     «.»-повтор, 10 заданий, оценка, запись task_results/items/
    #     attempts) и «Сравнение» с досрочным выходом (completed=false).
    #     Класс в профиле ставим заранее: диалог выбора класса модален
    #     (покрыт тестами + ручная проверка), шаги цепочки собираем
    #     вместо QTimer — в offscreen-цикле таймеры сами не тикают (блок 3)
    import psycopg2 as _pg
    from config import config as _cfg
    from recognition.math_table import MATH_TABLE as _MATH
    _conn = _pg.connect(_cfg.DATABASE_URL)
    with _conn.cursor() as _cur:
        # класс 3 в профиле — генератор берёт его без диалога
        _cur.execute(
            "INSERT INTO students (student_id, class) VALUES (%s, %s)"
            " ON CONFLICT (student_id)"
            " DO UPDATE SET class = EXCLUDED.class",
            (TEST_STUDENT, 3))
    _conn.commit()
    _conn.close()

    _POINT_KEYS = [Qt.Key.Key_7, Qt.Key.Key_4, Qt.Key.Key_1,
                   Qt.Key.Key_8, Qt.Key.Key_5, Qt.Key.Key_2]  # точки 1..6

    def _math_key(page, key):
        page.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, KP, ""))

    def _type_math_symbol(page, symbol):
        """Набор символа точками: разряды pin → клавиши точек, + добавление."""
        pin = next(p for p, s in _MATH.items() if s == symbol)
        for i in range(6):
            if (pin // 10 ** i) % 10:
                _math_key(page, _POINT_KEYS[i])
        _math_key(page, Qt.Key.Key_Plus)

    mp._steps = []
    mp._scheduler = lambda delay_ms, fn: mp._steps.append(fn)

    def _run_steps(limit=60):
        for _ in range(limit):
            if not mp._steps:
                return
            mp._steps.pop(0)()

    w.navigate("math")
    spoken.clear()
    check("этап 3: повторный вход — снова выбор тренировки",
          mp.state == "choose")
    # «Примеры» (пункт 1) — Enter на списке
    mp.choose_list.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier, "\r"))
    check("этап 3: «Примеры» — экран ввода кода ученика",
          mp.state == "id")
    mp.id_edit.setText(TEST_STUDENT)
    mp._confirm_student_id()
    check("этап 3: тренировка начата, класс из профиля (3)",
          _wait(app, lambda: mp._module is not None))
    module = mp._module
    check("этап 3: тема — «Примеры, 3 класс»",
          module.topic == "Примеры, 3 класс")
    _run_steps()
    check("этап 3: задание 1 прозвучало и показано крупно",
          module.current is not None
          and mp.task_label.text() == module.current.prompt
          and mp.progress_label.text().startswith("Задание 1 из 10"))
    # Гейт цифрового знака (ТЗ §3): цифра без ⠼ — подсказка БЕЗ списания
    spoken.clear()
    _type_math_symbol(mp, "5")
    check("этап 3: цифра без цифрового знака — подсказка, попытка НЕ списана",
          spoken == ["Наберите цифровой знак перед числом"]
          and module._state[0]["attempts"] == [])
    # «.» повторяет задание, не списывая попытку
    _math_key(mp, Qt.Key.Key_Period)
    check("этап 3: «.» повторяет озвучку задания",
          spoken[-1] == module.current.speech)
    # Полный прогон: 10 заданий, ответ = цифровой знак + число
    spoken.clear()
    for _ in range(module.total):
        answer = module.current.correct
        _type_math_symbol(mp, "⠼")
        for ch in answer:
            _type_math_symbol(mp, ch)
        _math_key(mp, Qt.Key.Key_Minus)      # отправить ответ
        _run_steps()
    check("этап 3: 10 заданий пройдены, все решены",
          module._finished and module._solved == module.total)
    check("этап 3: цепочка завершения вернула к выбору тренировки",
          mp.state == "choose" and mp._module is None)

    conn = _pg.connect(_cfg.DATABASE_URL)
    conn.autocommit = True
    cur = conn.cursor()

    def _one(sql, params):
        cur.execute(sql, params)
        return cur.fetchone()

    check("этап 3: task_results — полная тренировка с оценкой 5",
          _wait(app, lambda: _one(
              "SELECT grade, solved, total, completed FROM task_results"
              " WHERE student_id = %s AND topic = %s",
              (TEST_STUDENT, "Примеры, 3 класс")) == (5, 10, 10, True)))
    check("этап 3: task_items — все 10 решены с первой попытки",
          _one(
              "SELECT COUNT(*) FROM task_items i"
              " JOIN task_results r ON r.id = i.result_id"
              " WHERE r.student_id = %s AND i.solved_first",
              (TEST_STUDENT,))[0] == 10)
    check("этап 3: task_attempts — по одной попытке на задание",
          _one(
              "SELECT COUNT(*) FROM task_attempts a"
              " JOIN task_items i ON i.id = a.item_id"
              " JOIN task_results r ON r.id = i.result_id"
              " WHERE r.student_id = %s", (TEST_STUDENT,))[0] == 10)

    # «Сравнение»: код уже известен — сразу тренировка; один знак,
    # затем досрочный выход («← В меню») — completed=false
    mp.choose_list.setCurrentRow(1)
    mp.choose_list.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Return,
        Qt.KeyboardModifier.NoModifier, "\r"))
    check("этап 3: «Сравнение» стартовало без повторного кода",
          _wait(app, lambda: mp._module is not None
                and mp._module.kind == "Сравнение"))
    _run_steps()
    sign = mp._module.current.correct
    _type_math_symbol(mp, sign)             # один знак, без ⠼
    _math_key(mp, Qt.Key.Key_Minus)
    _run_steps()
    check("этап 3: знак сравнения принят, задание 2",
          mp._module.position == 2)
    mp.findChild(QPushButton, "backButton").click()
    check("этап 3: досрочный выход — возврат в меню",
          w.stack.currentWidget() is w.menu_page)
    check("этап 3: досрочный выход — completed=false, оценка по отвечённым",
          _wait(app, lambda: _one(
              "SELECT solved, total, completed FROM task_results"
              " WHERE student_id = %s AND NOT completed",
              (TEST_STUDENT,)) == (1, 10, False)))
    cur.close()
    conn.close()

    # 2h. Этап 4 (ТЗ §4, §6): материалы по предметам на реальной БД —
    #     импорт шаблона из templates/ (идемпотентность: повтор — все
    #     строки «обновлено»), сквозное прохождение ДВУХ предметов
    #     (литература и русский язык — демо-данные шаблона) от входа
    #     до записи в task_results/task_items/task_attempts. Класс 5 в
    #     профиле ставим заранее (диалог класса модален — покрыт
    #     тестами + ручная проверка, идиома блока 2g)
    from pathlib import Path as _P
    from content.parser import parse_workbook as _parse_wb
    _TEMPLATE = _P(__file__).resolve().parents[1] / "templates" / \
        "шаблон_материалов.xlsx"
    _rows, _rejected = _parse_wb(_TEMPLATE)
    check("этап 4: шаблон материалов парсится без отклонений",
          len(_rows) == 23 and not _rejected)
    _items = [{"class": r.klass, "subject": r.subject, "topic": r.topic,
               "kind": r.kind, "text": r.text, "answers": list(r.answers)}
              for r in _rows]
    from database import StudentDB as _SDB
    _db = _SDB()
    ins1, upd1 = _db.import_content_items(_items)
    ins2, upd2 = _db.import_content_items(_items)
    check("этап 4: первый импорт — 23 строки (новые или обновлено)",
          ins1 + upd1 == 23)
    check("этап 4: повторный импорт — дублей нет, все обновлены",
          ins2 == 0 and ins2 + upd2 == 23)

    _conn4 = _pg.connect(_cfg.DATABASE_URL)
    _conn4.autocommit = True
    _cur4 = _conn4.cursor()

    def _one4(sql, params):
        _cur4.execute(sql, params)
        return _cur4.fetchone()

    def _all4(sql, params):
        _cur4.execute(sql, params)
        return _cur4.fetchall()

    _cur4.execute("UPDATE students SET class = 5 WHERE student_id = %s",
                  (TEST_STUDENT,))

    sub = w.subjects_page
    sub._steps = []
    sub._scheduler = lambda delay_ms, fn: sub._steps.append(fn)

    def _run_subject_steps(limit=60):
        for _ in range(limit):
            if not sub._steps:
                return
            sub._steps.pop(0)()

    from recognition.braille_table import BRAILLE_TABLE as _BT

    def _type_word(page, word):
        """Набор слова буквами Брайля: разряды pin → клавиши точек."""
        for ch in word:
            pin = next(p for p, c in _BT.items() if c == ch.upper())
            for i in range(6):
                if (pin // 10 ** i) % 10:
                    _math_key(page, _POINT_KEYS[i])
            _math_key(page, Qt.Key.Key_Plus)
        _math_key(page, Qt.Key.Key_Minus)   # отправить ответ

    _labels_ok = [True]

    def _pass_topic(page):
        """Полный прогон тренировки верными ответами; попутно —
        слово диктанта скрыто на экране, вопрос показан. Конец
        цепочки завершения гасит _module (None) — это и есть выход."""
        _run_subject_steps()
        while page._module is not None and not page._module._finished:
            task = page._module.current
            shown = page.task_label.text()
            if task.kind == "диктант" and shown != "":
                _labels_ok[0] = False
            if task.kind == "вопрос" and shown != task.prompt:
                _labels_ok[0] = False
            _type_word(page, task.correct)
            _run_subject_steps()

    spoken.clear()
    w.navigate("subjects")
    check("этап 4: вход — озвученная загрузка материалов",
          sub.state == "loading" and spoken == ["Загрузка материалов"])
    check("этап 4: после загрузки — ввод кода ученика",
          _wait(app, lambda: sub.state == "id"))
    sub.id_edit.setText(TEST_STUDENT)
    sub._confirm_student_id()
    check("этап 4: класс 5 из профиля — выбор предмета",
          _wait(app, lambda: sub.state == "subjects"
                and sub.choose_list.count() == 2))
    check("этап 4: предметы класса — динамический список",
          [sub.choose_list.item(i).text() for i in range(2)]
          == ["литература", "русский язык"])
    # Литература → тема «Буратино» (у класса 5 одна тема)
    sub._select_item(sub.choose_list.item(0))
    check("этап 4: выбор предмета ведёт к темам",
          _wait(app, lambda: sub.state == "topics"))
    sub._select_item(sub.choose_list.item(0))
    check("этап 4: тренировка литературы началась",
          _wait(app, lambda: sub.state == "training"
                and sub._module is not None
                and sub._module.subject == "литература"))
    check("этап 4: тема тренировки — Буратино, набор 8 (< 10 — все)",
          sub._module.topic == "Буратино" and sub._module.total == 8)
    _pass_topic(sub)
    check("этап 4: литература пройдена — возврат к темам",
          sub.state == "topics" and sub._module is None)
    check("этап 4: слово диктанта скрыто, вопрос показан",
          _labels_ok[0])
    # Русский язык: повторный вход (визит сброшен), класс уже в профиле
    w.navigate("menu")
    w.navigate("subjects")
    _wait(app, lambda: sub.state == "id")
    sub.id_edit.setText(TEST_STUDENT)
    sub._confirm_student_id()
    check("этап 4: второй вход — снова выбор предмета",
          _wait(app, lambda: sub.state == "subjects"))
    sub._select_item(sub.choose_list.item(1))       # русский язык
    _wait(app, lambda: sub.state == "topics")
    sub._select_item(sub.choose_list.item(0))       # «Состав слова»
    check("этап 4: тренировка русского языка началась",
          _wait(app, lambda: sub.state == "training"
                and sub._module is not None
                and sub._module.subject == "русский язык"))
    check("этап 4: тема — Состав слова, набор 6",
          sub._module.topic == "Состав слова" and sub._module.total == 6)
    _labels_ok[0] = True
    _pass_topic(sub)
    w.navigate("menu")

    check("этап 4: task_results — два предмета, оценка 5, решено всё",
          _wait(app, lambda: sorted(r[0] for r in _all4(
              "SELECT subject FROM task_results WHERE student_id = %s"
              " AND completed AND grade = 5 AND solved = total"
              " AND subject <> 'математика'",
              (TEST_STUDENT,))) == ["литература", "русский язык"]))
    check("этап 4: task_items/attempts — два результата, 14 заданий",
          _one4(
              "SELECT COUNT(DISTINCT i.result_id), COUNT(a.id)"
              " FROM task_items i"
              " JOIN task_results r ON r.id = i.result_id"
              " JOIN task_attempts a ON a.item_id = i.id"
              " WHERE r.student_id = %s AND r.subject <> 'математика'",
              (TEST_STUDENT,)) == (2, 14))
    check("этап 4: попытки — по одной на задание (все верные)",
          _one4(
              "SELECT COUNT(*) FROM task_attempts a"
              " JOIN task_items i ON i.id = a.item_id"
              " JOIN task_results r ON r.id = i.result_id"
              " WHERE r.student_id = %s AND a.attempt_no = 1"
              " AND r.subject <> 'математика'",
              (TEST_STUDENT,))[0] == 14)
    _cur4.close()
    _conn4.close()
    # Материалы шаблона остаются в стендовой БД как демо-данные двух
    # предметов (повторный прогон verify идемпотентно их обновляет)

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

    # Очистка тестовых данных (каскадом уйдут результаты) — ДО блока
    # отчётов: вкладка «Отчёты» проверяется на чистых демо-данных
    # db/demo_data.sql (16 работ, все три типа)
    cur.execute("DELETE FROM students WHERE student_id = %s", (TEST_STUDENT,))
    conn.commit()
    cur.close()
    conn.close()
    print("   [OK]  тестовый ученик удалён из БД")

    # 4b. Этап 5: вкладки админ-панели — «Ученики» + «Отчёты»; вкладка
    #     «Отчёты» на реальной БД (стендовые данные + демо-данные всех
    #     трёх типов из db/demo_data.sql): UNION-таблица, сводка,
    #     фильтры меняют модель, ошибки и экспорт в файл. Числа
    #     сверяются на фильтре демо-ученика — они не зависят от
    #     реальных данных стенда
    check("этап 5: панель — вкладки «Ученики» и «Отчёты»",
          panel.tabs.count() == 2
          and panel.tabs.tabText(0) == "Ученики"
          and panel.tabs.tabText(1) == "Отчёты")
    check("этап 5: старт — вкладка «Ученики»",
          panel.tabs.currentWidget() is not panel.reports_tab)
    panel.tabs.setCurrentIndex(1)
    rt = panel.reports_tab
    check("этап 5: вкладка «Отчёты» открывается",
          panel.tabs.currentWidget() is rt)
    check("этап 5: отчёт загружен (UNION реальных и демо данных)",
          _wait(app, lambda: len(rt.model._rows) > 0)
          and "Работ:" in rt.summary_label.text())
    # фильтры: динамические списки из БД (демо-данные П-54)
    subjects = [rt.subject_combo.itemText(i)
                for i in range(rt.subject_combo.count())]
    check("этап 5: предметы — все/диктанты/динамический список",
          subjects[0] == "все" and subjects[1] == "диктанты (буквы)"
          and {"литература", "математика", "русский язык"}
          <= set(subjects))
    demo_students = [rt.student_combo.itemText(i)
                     for i in range(rt.student_combo.count())
                     if "Демо" in rt.student_combo.itemText(i)]
    check("этап 5: ученики — «все» + демо-ученики в списке",
          rt.student_combo.itemText(0) == "все"
          and demo_students == ["Демо 1", "Демо 2", "Демо 3", "Демо 4"])
    # фильтр ученика «Демо 1»: 4 диктанта + 2 тренировки = 6 работ;
    # средний (5+5+3+5+5+4)/6 = 4.5; с первой попытки 34 слова + 16
    # заданий = 50 из 60 (демо-данные известны точно)
    rt.student_combo.setCurrentText("Демо 1")
    check("этап 5: фильтр ученика меняет модель (6 работ «Демо 1»)",
          _wait(app, lambda: len(rt.model._rows) == 6))
    check("этап 5: сводка по фильтру — средний 4.5 и доля 50 из 60",
          rt.summary_label.text() ==
          "Работ: 6 · Средний балл: 4.5 · С первой попытки: 50 из 60 (83 %)")
    check("этап 5: строки UNION — диктанты и тренировки вместе",
          {r["subject"] for r in rt.model._rows} ==
          {"диктанты (буквы)", "математика"})
    # класс 5 — только «Демо 3» (реальные ученики стенда без класса):
    # диктант + литература + русский язык
    rt.student_combo.setCurrentIndex(0)          # «все»
    _wait(app, lambda: len(rt.model._rows) > 6)
    rt.class_combo.setCurrentIndex(5)           # «5» (0 — «все»)
    check("этап 5: фильтр класса — 3 работы «Демо 3»",
          _wait(app, lambda: len(rt.model._rows) == 3)
          and {r["student"] for r in rt.model._rows} == {"Демо 3"})
    # предмет «литература» — только тренировки литературы (2 демо)
    rt.class_combo.setCurrentIndex(0)           # «все»
    _wait(app, lambda: len(rt.model._rows) > 6)
    rt.subject_combo.setCurrentText("литература")
    check("этап 5: фильтр предмета — только его тренировки",
          _wait(app, lambda: len(rt.model._rows) == 2)
          and all(r["subject"] == "литература" for r in rt.model._rows))
    # период «текущий месяц»: показываются только даты текущего месяца
    # (структурная проверка — не зависит от дат реальных данных)
    rt.subject_combo.setCurrentIndex(0)         # «все»
    _wait(app, lambda: len(rt.model._rows) > 6)
    import time as _time_mod
    rt.period_combo.setCurrentText("текущий месяц")
    month_prefix = _time_mod.strftime("%Y-%m")
    check("этап 5: фильтр периода (месяц) — только свежие даты",
          _wait(app, lambda: rt.summary_label.text() != ""
                and all(r["date"].startswith(month_prefix)
                        for r in rt.model._rows)))
    rt.period_combo.setCurrentText("всё время")
    _wait(app, lambda: len(rt.model._rows) > 6)
    # фильтр «диктанты (буквы)» — ветка заданий исключена: у «Демо 1»
    # только 4 диктанта
    rt.subject_combo.setCurrentText("диктанты (буквы)")
    rt.student_combo.setCurrentText("Демо 1")
    check("этап 5: предмет «диктанты (буквы)» — без тренировок",
          _wait(app, lambda: len(rt.model._rows) == 4)
          and all(r["subject"] == "диктанты (буквы)"
                  for r in rt.model._rows))
    rt.subject_combo.setCurrentIndex(0)          # «все»
    rt.student_combo.setCurrentIndex(0)         # «все»
    # частые ошибки по всем данным (кнопка): слова диктантов (мама —
    # у Демо 1 и Демо 2) и задания с неверными попытками («2 + 6»
    # ошиблось у двух учеников)
    mistakes_data = {}
    orig_show = rt._on_mistakes

    def _collect(mistakes):
        mistakes_data.update(mistakes)

    rt._on_mistakes = _collect
    rt._show_mistakes()
    check("этап 5: частые ошибки загружены",
          _wait(app, lambda: mistakes_data)
          and len(mistakes_data["words"]) > 0
          and len(mistakes_data["tasks"]) > 0)
    check("этап 5: ошибки — топ слов и заданий с неверными попытками",
          any(w == "мама" and n == 2 for w, n in mistakes_data["words"])
          and any(t["prompt"] == "2 + 6" and t["times"] == 2
                  and t["students"] == 2 for t in mistakes_data["tasks"]))
    # экспорт фильтра «Демо 1» в файл (минуя диалог: путь известен)
    rt.student_combo.setCurrentText("Демо 1")
    _wait(app, lambda: len(rt.model._rows) == 6)
    import tempfile as _tempfile
    with _tempfile.TemporaryDirectory() as tmpdir:
        xlsx_path = os.path.join(tmpdir, "отчёт_проверка.xlsx")
        rt._write_export(xlsx_path, rt.model._rows, rt._summary,
                         mistakes_data)
        check("этап 5: экспорт в Excel создаёт файл",
              os.path.exists(xlsx_path) and os.path.getsize(xlsx_path) > 0)
        from openpyxl import load_workbook as _load_wb
        wb = _load_wb(xlsx_path)
        ws = wb["Отчёт"]
        check("этап 5: файл соответствует фильтру (6 строк + сводка)",
              [c.value for c in ws[1]][:5] == ["Дата", "Ученик", "Класс",
                                               "Предмет", "Тема"]
              and ws.cell(row=7, column=1).value is not None
              and ws.cell(row=8, column=1).value is None
              and ws.cell(row=9, column=1).value == "Сводка")
    rt._on_mistakes = orig_show
    panel.tabs.setCurrentIndex(0)
    check("этап 5: возврат на вкладку «Ученики»",
          panel.tabs.currentWidget() is not rt)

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
