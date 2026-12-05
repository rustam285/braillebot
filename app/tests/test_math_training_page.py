"""
Экран «Математика» — этап 3 (ТЗ §2.3, §3, §5): вход-выбор «Примеры /
Сравнение / Свободный набор» (стрелки + Enter, озвучен), ввод кода
ученика, гейт цифрового знака при наборе числа (подсказка БЕЗ списания
попытки), ввод знака сравнения, Backspace/Esc/`−`/`.`, диалог выбора
класса (переиспользуемый виджет), завершение тренировки. Свободный
набор этапа 1 покрыт test_math_page.py без правок. Headless, звук
заглушён; БД-путь старт тренировки идёт через двойник воркера.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QHideEvent, QKeyEvent
from PySide6.QtWidgets import QApplication

import gui.pages.math as math_mod
from gui.widgets import ClassDialog, VoiceListWidget
from recognition.math_table import MATH_TABLE
from tasks import TaskModule

KP = Qt.KeyboardModifier.KeypadModifier
NO = Qt.KeyboardModifier.NoModifier


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def press(page, key, text, mod=KP):
    page.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, mod, text))


def _pin_for(symbol: str) -> int:
    """pin-код символа мат-таблицы (для набора ответа точками)."""
    for pin, s in MATH_TABLE.items():
        if s == symbol:
            return pin
    raise AssertionError(f"символа нет в мат-таблице: {symbol}")


class FakeScheduler:
    """Собирает отложенные шаги тренировки; run_all() крутит цепочку."""

    def __init__(self):
        self.steps = []

    def __call__(self, delay_ms, fn):
        self.steps.append(fn)

    def run_all(self, limit: int = 100):
        for _ in range(limit):
            if not self.steps:
                return
            self.steps.pop(0)()


@pytest.fixture
def page(qapp, monkeypatch):
    monkeypatch.setattr("audio.play_sound", lambda ref: None)
    monkeypatch.setattr(math_mod, "play_sound", lambda ref: None)
    monkeypatch.setattr("speech.tts.TTSWorker.say",
                        lambda self, text: None)

    p = math_mod.MathPage(navigate=lambda *a, **k: None)
    # Сохранение результата — заглушка по умолчанию: реальный StudentDB
    # уходит в db_worker (живой QThread) и пишет в БД из .env; тесты,
    # которым нужна запись, перезаписывают этот атрибут своим сбором
    monkeypatch.setattr(p.db, "save_task_result", lambda **kw: None)
    sched = FakeScheduler()
    p._scheduler = sched           # шаги цепочки собираем вручную
    yield p

    from core.session import session
    session.input_mode = "normal"


def _say_log(page, monkeypatch):
    spoken = []
    monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
    return spoken


def _start_training_directly(page, grade: int, kind: str):
    """Запуск тренировки мимо БД: генератор реальный, задания читаем из
    module.current (тесту не важно, какие именно числа выпали)."""
    page._pending_kind = kind
    page._student_id = "Тест"
    page._launch_training(grade)
    page._scheduler.run_all()      # анонс → первое задание


def _type_answer(page, answer: str):
    """Набор ответа точками: цифры — после цифрового знака, знак — сам."""
    if answer.isdigit():
        page._training_add(_pin_for("⠼"))
    for ch in answer:
        page._training_add(_pin_for(ch))


def _send(page):
    """Numpad −: отправить ответ."""
    press(page, Qt.Key.Key_Minus, "-", KP)


def _run_verdict(page):
    page._scheduler.run_all()      # вердикт → следующий анонс


# ── Вход: выбор тренировки ────────────────────────────────────────

class TestChooseState:
    def test_enter_choose_announces_and_lists_three(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        page._enter_choose()
        assert page.state == "choose"
        assert page.choose_list.count() == 3
        assert [page.choose_list.item(i).text() for i in range(3)] == \
            ["Примеры", "Сравнение", "Свободный набор"]
        assert spoken == [
            "Выберите тренировку: стрелки — выбор, Enter — подтвердить"
        ]

    def test_free_item_opens_free_mode(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        page._enter_choose()
        page._select_item(page.choose_list.item(2))   # «Свободный набор»
        assert page.state == "free"
        assert spoken[-1] == "Свободный набор"

    def test_examples_item_without_code_asks_code(self, page):
        page._enter_choose()
        page._select_item(page.choose_list.item(0))   # «Примеры»
        assert page.state == "id"
        assert page._pending_kind == "Примеры"

    def test_show_event_enters_choose(self, qapp, monkeypatch):
        monkeypatch.setattr("audio.play_sound", lambda ref: None)
        monkeypatch.setattr(math_mod, "play_sound", lambda ref: None)
        monkeypatch.setattr("speech.tts.TTSWorker.say",
                            lambda self, text: None)
        from PySide6.QtGui import QShowEvent
        from gui.pages.math import MathPage
        p = MathPage(navigate=lambda *a, **k: None)
        p._scheduler = FakeScheduler()
        p.showEvent(QShowEvent())
        assert p.state == "choose"


# ── Старт тренировки через БД-двойник ─────────────────────────────

class _SyncWorker:
    """Двойник DatabaseWorker: сигналы done/failed эмитятся отложенным
    тиком — экран подписывается на задачу ПОСЛЕ submit (паттерн
    tests/test_admin_panel.py), мгновенный emit он бы не увидел."""

    def __init__(self, app):
        self._app = app

    def submit(self, fn):
        from database.db_worker import DbTask
        from PySide6.QtCore import QTimer
        task = DbTask()

        def _run():
            try:
                result = fn()
            except Exception as e:
                task.failed.emit(str(e))
            else:
                task.done.emit(result)

        QTimer.singleShot(0, _run)
        return task


@pytest.fixture
def sync_worker(qapp, monkeypatch):
    monkeypatch.setattr(math_mod, "get_db_worker",
                        lambda: _SyncWorker(qapp))


def _flush(qapp):
    """Прокрутка цикла событий: отложенный тик двойника воркера."""
    for _ in range(10):
        qapp.processEvents()


class TestTrainingStart:
    def test_code_then_profile_class_launches(self, qapp, page, sync_worker,
                                              monkeypatch):
        monkeypatch.setattr(page.db, "ensure_student", lambda code: None)
        monkeypatch.setattr(page.db, "get_student_class", lambda code: 3)
        spoken = _say_log(page, monkeypatch)
        page._enter_choose()
        page._select_item(page.choose_list.item(0))
        page.id_edit.setText("Ученик 3к")
        page._confirm_student_id()
        _flush(qapp)
        assert page.state == "training"
        assert page._module is not None
        assert page._module.grade == 3
        assert page._module.kind == "Примеры"
        page._scheduler.run_all()
        assert page.task_label.text() == page._module.current.prompt
        assert page.progress_label.text() == \
            "Задание 1 из 10 · Примеры, 3 класс"
        # код запомнен: следующая тренировка без повторного ввода
        page._training_done()
        page._select_item(page.choose_list.item(1))   # «Сравнение»
        _flush(qapp)
        assert page._module.kind == "Сравнение"

    def test_empty_code_hint(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        page._enter_choose()
        page._select_item(page.choose_list.item(0))
        page.id_edit.setText("   ")
        page._confirm_student_id()
        assert spoken[-1] == "Поле пустое. Введите код ученика"

    def test_no_class_opens_dialog_and_saves_choice(
            self, qapp, page, sync_worker, monkeypatch):
        monkeypatch.setattr(page.db, "ensure_student", lambda code: None)
        monkeypatch.setattr(page.db, "get_student_class", lambda code: None)
        saved = []
        monkeypatch.setattr(page.db, "update_student_class",
                            lambda code, klass: saved.append((code, klass)))

        class FakeDialog:
            def __init__(self, classes, tts=None, parent=None):
                assert classes == [1, 2, 3, 4]
            def exec(self):
                return True
            def selected(self):
                return 2

        monkeypatch.setattr(math_mod, "ClassDialog", FakeDialog)
        page._enter_choose()
        page._select_item(page.choose_list.item(1))   # «Сравнение»
        page.id_edit.setText("Ученик без класса")
        page._confirm_student_id()
        _flush(qapp)
        assert saved == [("Ученик без класса", 2)]
        assert page._module.grade == 2 and page._module.kind == "Сравнение"

    def test_dialog_escape_returns_to_choose(self, qapp, page, sync_worker,
                                             monkeypatch):
        monkeypatch.setattr(page.db, "ensure_student", lambda code: None)
        monkeypatch.setattr(page.db, "get_student_class", lambda code: None)
        spoken = _say_log(page, monkeypatch)

        class FakeDialog:
            def __init__(self, classes, tts=None, parent=None):
                pass
            def exec(self):
                return False
            def selected(self):
                return None

        monkeypatch.setattr(math_mod, "ClassDialog", FakeDialog)
        page._enter_choose()
        page._select_item(page.choose_list.item(0))
        page.id_edit.setText("Ученик Б")
        page._confirm_student_id()
        _flush(qapp)
        assert spoken[-2:] == ["Класс не выбран",
                               "Выберите тренировку: стрелки — выбор, "
                               "Enter — подтвердить"]
        assert page.state == "choose"

    def test_class_out_of_math_range_also_opens_dialog(
            self, qapp, page, sync_worker, monkeypatch):
        # класс 7 (предметы 5-11 будут позже) — для математики диалог
        monkeypatch.setattr(page.db, "ensure_student", lambda code: None)
        monkeypatch.setattr(page.db, "get_student_class", lambda code: 7)

        class FakeDialog:
            def __init__(self, classes, tts=None, parent=None):
                pass
            def exec(self):
                return True
            def selected(self):
                return 1

        monkeypatch.setattr(math_mod, "ClassDialog", FakeDialog)
        page._enter_choose()
        page._select_item(page.choose_list.item(0))
        page.id_edit.setText("Ученик 7к")
        page._confirm_student_id()
        _flush(qapp)
        assert page._module.grade == 1


# ── Гейт цифрового знака (ТЗ §3) ──────────────────────────────────

class TestAnswerGate:
    def test_digit_without_number_sign_hint_not_added(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        page._training_add(_pin_for("5"))          # цифра без ⠼
        assert spoken[-1] == "Наберите цифровой знак перед числом"
        assert page.text() == ""
        assert page._module._state[0]["attempts"] == []

    def test_sign_in_example_rejected(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        page._training_add(_pin_for("⠼"))
        page._training_add(_pin_for("+"))          # знак действия
        assert spoken[-1] == "В ответе — только число"
        assert page.text() == "⠼"

    def test_second_number_sign_rejected(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        page._training_add(_pin_for("⠼"))
        page._training_add(_pin_for("2"))
        page._training_add(_pin_for("⠼"))
        assert spoken[-1] == "Цифровой знак уже набран"
        assert page.text() == "⠼2"

    def test_comparison_sign_typed_directly(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 2, "Сравнение")
        page._training_add(_pin_for(">"))
        assert page.text() == ">"
        assert spoken[-1] == "больше"

    def test_comparison_digit_rejected(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 2, "Сравнение")
        page._training_add(_pin_for("5"))
        assert spoken[-1] == "Наберите знак сравнения"
        assert page.text() == ""

    def test_comparison_second_sign_rejected(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 2, "Сравнение")
        page._training_add(_pin_for("="))
        page._training_add(_pin_for("<"))
        assert spoken[-1] == "Ответ — один знак"
        assert page.text() == "="

    def test_esc_clears_answer_with_announce(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        page._training_add(_pin_for("⠼"))
        page._training_add(_pin_for("2"))
        press(page, Qt.Key.Key_Escape, "", NO)
        assert page.text() == ""
        assert spoken[-1] == "Ответ очищен"

    def test_backspace_pops_last_digit(self, page, monkeypatch):
        _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        page._training_add(_pin_for("⠼"))
        page._training_add(_pin_for("2"))
        page._training_add(_pin_for("5"))
        assert page.text() == "⠼25"
        press(page, Qt.Key.Key_Backspace, "", NO)
        assert page.text() == "⠼2"

    def test_empty_submit_hint_no_attempt(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        _send(page)                                # пустой ответ
        assert spoken[-1] == "Наберите ответ"
        assert page._module._state[0]["attempts"] == []


# ── Поток тренировки на экране ────────────────────────────────────

class TestTrainingFlow:
    def test_full_answer_path_echo_and_next(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        answer = page._module.current.correct
        _type_answer(page, answer)
        _send(page)
        # эхо ответа целиком (число цифрами)
        assert spoken[-1] == answer
        _run_verdict(page)
        assert page._module.position == 2
        assert page.task_label.text() == page._module.current.prompt
        assert page.progress_label.text().startswith("Задание 2 из 10")
        # ответ сброшен к следующему заданию
        assert page.text() == ""

    def test_wrong_answer_then_correct(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        correct = page._module.current.correct
        _type_answer(page, "99")
        _send(page)
        _run_verdict(page)      # «неправильно» (звук) + автоповтор задания
        assert page._module.position == 1     # то же задание
        assert page._module._state[0]["attempts"] == ["99"]
        # вводим правильный ответ — задание решено со 2-й попытки
        _type_answer(page, correct)
        _send(page)
        _run_verdict(page)
        assert page._module.position == 2
        assert page._module._state[0]["solved"] is True
        assert page._module._state[0]["solved_first"] is False

    def test_period_repeats_task_speech(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        speech = page._module.current.speech
        press(page, Qt.Key.Key_Period, ".", KP)    # Numpad .
        assert spoken[-1] == speech
        # попытка не списана
        assert page._module._state[0]["attempts"] == []

    def test_comparison_full_answer(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 2, "Сравнение")
        sign = page._module.current.correct
        page._training_add(_pin_for(sign))
        _send(page)
        assert spoken[-1] == {"<": "меньше", ">": "больше",
                              "=": "равно"}[sign]
        _run_verdict(page)
        assert page._module.position == 2

    def test_leaving_page_saves_and_stops(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        saved = []
        monkeypatch.setattr(page.db, "save_task_result",
                            lambda **kw: saved.append(kw))
        _start_training_directly(page, 3, "Примеры")
        _type_answer(page, page._module.current.correct)
        _send(page)
        module = page._module
        page._leave_page()        # «← В меню»
        # досрочный выход: сохранено completed=false, цепочка погашена
        row = saved[0]
        assert row["completed"] is False and row["total"] == 10
        assert module._finished is True
        assert spoken[-1] == "Тренировка прервана. Ваша оценка 5"
        # модуль снимает страница в hideEvent (см. следующий тест)

    def test_hide_event_stops_training(self, page, monkeypatch):
        saved = []
        monkeypatch.setattr(page.db, "save_task_result",
                            lambda **kw: saved.append(kw))
        _start_training_directly(page, 3, "Примеры")
        _type_answer(page, page._module.current.correct)
        _send(page)
        module = page._module
        page.hideEvent(QHideEvent())
        assert module._alive is False          # shutdown погасил цепочку
        assert saved and saved[0]["completed"] is False
        assert page._student_id is None         # визит завершён
        assert page._module is None

    def test_training_done_returns_to_choose(self, page, monkeypatch):
        spoken = _say_log(page, monkeypatch)
        _start_training_directly(page, 3, "Примеры")
        module = page._module
        # проходим все 10 заданий верно; цепочка завершения сама
        # вызывает on_finish (последний шаг _done) — экран в выбор
        for _ in range(10):
            _type_answer(page, module.current.correct)
            _send(page)
            page._scheduler.run_all()
        assert module._finished
        assert "Ваша оценка 5" in spoken
        assert "Тренировка завершена" in spoken
        assert page.state == "choose"
        assert page._module is None
        assert page.progress_label.text() == ""


# ── Озвученный список (общий виджет) ──────────────────────────────

class TestVoiceList:
    def test_arrows_wrap_around(self, qapp):
        w = VoiceListWidget()
        for item in ("a", "b", "c", "d"):
            w.addItem(item)
        w.setCurrentRow(0)
        w.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Up, NO, ""))
        assert w.currentRow() == 3              # заворот вверх
        w.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Down, NO, ""))
        assert w.currentRow() == 0              # заворот вниз

    def test_left_right_also_move(self, qapp):
        w = VoiceListWidget()
        for item in ("a", "b"):
            w.addItem(item)
        w.setCurrentRow(0)
        w.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Right, NO, ""))
        assert w.currentRow() == 1

    def test_enter_emits_activated(self, qapp):
        w = VoiceListWidget()
        for item in ("a", "b"):
            w.addItem(item)
        w.setCurrentRow(1)
        fired = []
        w.activated.connect(lambda index: fired.append(index.row()))
        w.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return, NO, "\r"))
        assert fired == [1]

    def test_every_arrow_changes_item(self, qapp):
        # каждое нажатие стрелки меняет пункт — currentItemChanged
        # стреляет и озвучка обязательна (никакое нажатие не молчит)
        w = VoiceListWidget()
        for i in range(5):
            w.addItem(str(i))
        w.setCurrentRow(2)
        changed = []
        w.currentItemChanged.connect(
            lambda cur, prev: changed.append(cur.text()))
        for _ in range(10):                     # 10 стрелок по кругу
            w.keyPressEvent(QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Down, NO, ""))
        assert len(changed) == 10 and len(set(changed)) == 5


# ── Диалог выбора класса (ТЗ §5, переиспользуется этапом 4) ──────

class TestClassDialog:
    def _dialog(self, qapp, monkeypatch, classes=(1, 2, 3, 4)):
        spoken = []
        monkeypatch.setattr("speech.tts.TTSWorker.say",
                            lambda self, text: spoken.append(text))

        class _TTS:
            def say(self, text):
                spoken.append(text)

        from PySide6.QtCore import Qt as _Qt
        dlg = ClassDialog(list(classes), tts=_TTS())
        return dlg, spoken

    def test_lists_classes_and_announces_instruction(self, qapp, monkeypatch):
        dlg, spoken = self._dialog(qapp, monkeypatch)
        assert dlg.list.count() == 4
        assert [dlg.list.item(i).text() for i in range(4)] == \
            ["1 класс", "2 класс", "3 класс", "4 класс"]
        assert spoken == [
            "Выберите ваш класс: стрелки — выбор, Enter — подтвердить"
        ]

    def test_arrow_choice_voiced(self, qapp, monkeypatch):
        dlg, spoken = self._dialog(qapp, monkeypatch)
        dlg.list.setCurrentRow(2)
        assert spoken[-1] == "3 класс"
        dlg.list.setCurrentRow(1)
        assert spoken[-1] == "2 класс"

    def test_selected(self, qapp, monkeypatch):
        dlg, _ = self._dialog(qapp, monkeypatch)
        dlg.list.setCurrentRow(3)
        assert dlg.selected() == 4

    def test_custom_classes_for_stage4(self, qapp, monkeypatch):
        # этап 4 подаст классы с материалами (напр. 5 и 6)
        dlg, _ = self._dialog(qapp, monkeypatch, classes=(5, 6))
        assert [dlg.list.item(i).text() for i in range(2)] == \
            ["5 класс", "6 класс"]
        dlg.list.setCurrentRow(1)
        assert dlg.selected() == 6

    def test_enter_activates_accept(self, qapp, monkeypatch):
        dlg, _ = self._dialog(qapp, monkeypatch)
        dlg.list.setCurrentRow(1)
        dlg.list.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Return, NO, "\r"))
        # accepted после Enter: QDialog.Accepted == 1
        assert dlg.result() == 1
        assert dlg.selected() == 2
