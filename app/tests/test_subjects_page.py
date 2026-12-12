"""
Экран «Предметы» — этап 4 (ТЗ §4, §5.3–5.5): вход (загрузка материалов
→ код ученика → класс), динамический список предметов (один предмет —
автопереход к темам), выбор темы, тренировка материалов (диктант-слово
не показывается на экране, вопрос — крупно, гейт «одно слово», «.»-
повтор, отправка, выход). Пустые состояния озвучены: нет материалов
вообще; есть, но не для класса ученика.

БД-путь — двойник воркера (идиома test_math_training_page.py):
реальная БД не нужна. Headless (offscreen), звук заглушён.
"""

import os

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QHideEvent, QKeyEvent, QShowEvent
from PySide6.QtWidgets import QApplication

import gui.pages.subjects as subjects_mod
from gui.pages.subjects import SubjectsPage
from gui.widgets import ClassDialog, VoiceListWidget
from tasks.generator import Task

KP = Qt.KeyboardModifier.KeypadModifier
NO = Qt.KeyboardModifier.NoModifier

# Материалы двух предметов 5-го класса (демо-данные шаблона)
_LIT = [
    {"kind": "диктант", "text": "Буратино", "answers": ["Буратино"]},
    {"kind": "вопрос", "text": "Как звали папу Буратино?",
     "answers": ["Карло"]},
    {"kind": "вопрос", "text": "Как звали черепаху?",
     "answers": ["Тортила", "Тортилла"]},
]
_RUS = [
    {"kind": "диктант", "text": "ёлка", "answers": ["ёлка"]},
    {"kind": "вопрос", "text": "Слова с одинаковым значением?",
     "answers": ["синонимы"]},
]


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


class _SyncTask:
    """DbTask-двойник: сигналы done/failed эмитятся отложенным тиком —
    страница подписывается на задачу ПОСЛЕ submit (паттерн
    test_admin_panel.py), мгновенный emit она бы не увидела."""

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


def press(page, key, text, mod=KP):
    page.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, mod, text))


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def page(qapp, monkeypatch):
    monkeypatch.setattr("audio.play_sound", lambda ref: None)
    monkeypatch.setattr(subjects_mod, "play_sound", lambda ref: None)
    monkeypatch.setattr(subjects_mod, "get_db_worker", lambda: _SyncTask(qapp))
    monkeypatch.setattr("speech.tts.TTSWorker.say",
                        lambda self, text: None)
    # Ответы экрана читаем напрямую; методы БД переопределяет каждый тест
    p = SubjectsPage(navigate=lambda *a, **k: None)
    # Сохранение результата — заглушка по умолчению (Д-27: тесты логики
    # экрана не должны писать в живую БД)
    monkeypatch.setattr(p.db, "save_task_result", lambda **kw: None)
    sched = FakeScheduler()
    p._scheduler = sched
    yield p
    p._epoch += 1        # гасит ждущие ответы двойника воркера
    from core.session import session
    session.input_mode = "normal"


def _say_log(page, monkeypatch):
    spoken = []
    monkeypatch.setattr(page.tts, "say", lambda text: spoken.append(text))
    return spoken


def _flush(qapp, n: int = 12):
    """Прокрутка цикла событий: отложенные тики двойника воркера."""
    for _ in range(n):
        qapp.processEvents()


def _db(page, classes=None, subjects=None, topics=None, tasks=None,
        student_class=None, materials=True):
    """Методы StudentDB экрана с фиксированными ответами (materials=False
    — материалов нет вообще). Сохранения собираются в page._saved —
    список живёт на странице, повторный вызов не теряет записи."""
    if not materials:
        page.db.get_content_classes = lambda: []
    else:
        page.db.get_content_classes = lambda: list(classes or [5, 6])
    page.db.get_content_subjects = lambda klass: list(subjects or [])
    page.db.get_content_topics = lambda klass, subject: list(topics or [])
    page.db.get_content_tasks = lambda klass, subject, topic: \
        [dict(r) for r in (tasks or _LIT)]
    page.db.ensure_student = lambda code: None
    page.db.get_student_class = lambda code: student_class
    page._saved = []
    page.db.save_task_result = lambda **kw: page._saved.append(kw)
    page.db.update_student_class = lambda sid, klass: page._saved.append(
        ("class", sid, klass))
    return page._saved


def _enter_and_code(page, qapp, code="Ученик 5", **db_kwargs):
    """Вход на экран (showEvent → загрузка) + ввод кода; после — эпоха
    обработана, экран готов к следующему шагу (предмет/диалог)."""
    saved = _db(page, **db_kwargs)
    page.showEvent(QShowEvent())
    _flush(qapp)               # загрузка классов → ввод кода
    page.id_edit.setText(code)
    page._confirm_student_id()
    _flush(qapp)
    return saved


# ── Вход и пустые состояния ────────────────────────────────────────

class TestEntryAndEmptyStates:
    def test_no_materials_at_all(self, page, qapp, monkeypatch):
        """Материалов нет вообще: озвучено «попросите учителя», возврат
        в меню (ТЗ §5.5) — без запроса кода."""
        spoken = _say_log(page, monkeypatch)
        nav = []
        page._navigate = lambda name, **kw: nav.append(name)
        _db(page, materials=False)
        page.showEvent(QShowEvent())
        _flush(qapp)
        assert "Материалы ещё не загружены, попросите учителя" in spoken
        assert nav == ["menu"]

    def test_class_from_profile_no_dialog(self, page, qapp):
        """Класс в профиле (5) и есть материалы — диалога класса нет,
        сразу список предметов (ТЗ §4.1)."""
        _enter_and_code(page, qapp, student_class=5,
                        subjects=["литература", "русский язык"])
        assert page.state == "subjects"
        assert page._klass == 5
        assert [page.choose_list.item(i).text() for i in range(2)] == \
            ["литература", "русский язык"]

    def test_class_not_set_dialog_from_materials(self, page, qapp,
                                                 monkeypatch):
        """Класс не задан — диалог из классов С МАТЕРИАЛАМИ (не 1..11):
        Esc (exec=False) — «Класс не выбран», возврат в меню (ТЗ §4.1);
        список диалога получает классы материалов (5, 6)."""
        nav = []
        page._navigate = lambda name, **kw: nav.append(name)
        dialog_classes = []

        class FakeDialog:
            def __init__(self, classes, tts=None, parent=None):
                dialog_classes.append(list(classes))

            def exec(self):
                return False

            def selected(self):
                return None

        monkeypatch.setattr(subjects_mod, "ClassDialog", FakeDialog)
        _enter_and_code(page, qapp, student_class=None,
                        classes=[5, 6],
                        subjects=["литература", "русский язык"])
        assert dialog_classes == [[5, 6]]   # только классы с материалами
        _flush(qapp)
        assert nav == ["menu"]

    def test_materials_not_for_student_class(self, page, qapp, monkeypatch):
        """Материалы есть, но не для класса ученика: «Для вашего класса
        материалов нет», возврат в меню (ТЗ §4.2, §5.5)."""
        spoken = _say_log(page, monkeypatch)
        nav = []
        page._navigate = lambda name, **kw: nav.append(name)
        _enter_and_code(page, qapp, student_class=7, classes=[5, 6],
                        subjects=["литература"])
        assert "Для вашего класса материалов нет" in spoken
        assert nav == ["menu"]

    def test_class_saved_after_dialog_choice(self, page, qapp, monkeypatch):
        """Выбор класса в диалоге сохраняется в профиль и ведёт к
        предметам (этап 3: ClassDialog, ТЗ §4.1)."""
        saved = _db(page, student_class=None, classes=[5, 6],
                    subjects=["литература", "русский язык"])

        class FakeDialog:
            def __init__(self, classes, tts=None, parent=None):
                pass

            def exec(self):
                return True

            def selected(self):
                return 5

        monkeypatch.setattr(subjects_mod, "ClassDialog", FakeDialog)
        page.showEvent(QShowEvent())
        _flush(qapp)
        page.id_edit.setText("Ученик 5")
        page._confirm_student_id()
        _flush(qapp)
        assert ("class", "Ученик 5", 5) in saved
        assert page.state == "subjects"
        assert page._klass == 5


# ── Предметы и темы ────────────────────────────────────────────────

class TestSubjectTopicFlow:
    def test_single_subject_autotransition(self, page, qapp, monkeypatch):
        """Один предмет — выбор не предлагается: предмет назван и сразу
        темы (ТЗ §4.2, §5.5)."""
        spoken = _say_log(page, monkeypatch)
        _enter_and_code(page, qapp, student_class=5,
                        subjects=["литература"],
                        topics=["Буратино", "Дубровский"])
        assert page.state == "topics"
        assert page._subject == "литература"
        assert "Предмет: литература" in " ".join(spoken)
        assert [page.choose_list.item(i).text() for i in range(2)] == \
            ["Буратино", "Дубровский"]

    def test_two_subjects_choice(self, page, qapp):
        """Два предмета — озвученный выбор; Enter ведёт к темам
        выбранного предмета (ТЗ §4.2, §5.5)."""
        _enter_and_code(page, qapp, student_class=5,
                        subjects=["литература", "русский язык"],
                        topics=["Буратино"])
        assert page.state == "subjects"
        page.choose_list.setCurrentRow(1)       # русский язык
        # слот зовём напрямую со списковым пунктом (как в math-тестах):
        # сигнал itemActivated в PySide6 ждёт QListWidgetItem
        page._select_item(page.choose_list.item(1))
        _flush(qapp)
        assert page._subject == "русский язык"
        assert page.state == "topics"

    def test_period_repeats_current_item(self, page, qapp, monkeypatch):
        """«.» в списках — повторить текущий пункт (ТЗ §4.2–4.3)."""
        spoken = _say_log(page, monkeypatch)
        _enter_and_code(page, qapp, student_class=5,
                        subjects=["литература", "русский язык"],
                        topics=["Буратино"])
        spoken.clear()
        page.choose_list.setCurrentRow(1)
        page.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress,
                                     Qt.Key.Key_Period, KP, "."))
        assert spoken[-1] == "русский язык"

    def test_escape_from_lists_to_menu(self, page, qapp):
        """Esc в списках предмета/темы — возврат в меню (как в math)."""
        nav = []
        page._navigate = lambda name, **kw: nav.append(name)
        _enter_and_code(page, qapp, student_class=5,
                        subjects=["литература"], topics=["Буратино"])
        page.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress,
                                     Qt.Key.Key_Escape, NO, ""))
        assert nav == ["menu"]


# ── Тренировка материалов ──────────────────────────────────────────

def _start_training(page, qapp, tasks=None, **db_kwargs):
    """Вход до готовой тренировки (код → класс → один предмет → тема)."""
    _enter_and_code(page, qapp, student_class=5,
                    subjects=["литература"], topics=["Буратино"],
                    tasks=tasks, **db_kwargs)
    assert page.state == "topics"      # один предмет — автопереход
    # слот напрямую со списковым пунктом (сигнал ждёт QListWidgetItem)
    page._select_item(page.choose_list.item(0))
    _flush(qapp)                        # задания темы → старт
    assert page.state == "training"
    assert page._module is not None
    page._scheduler.run_all()      # анонс → первое задание
    return page._module


def _type_word(page, word: str):
    """Набор слова буквами: pin каждой буквы через _training_add
    (таблица Брайля хранит заглавные буквы)."""
    from recognition.braille_table import BRAILLE_TABLE
    for ch in word:
        pin = next(p for p, c in BRAILLE_TABLE.items()
                   if c == ch.upper())
        page._training_add(pin)
    assert page.text().upper() == word.upper()


def _send(page):
    press(page, Qt.Key.Key_Minus, "-", KP)


class TestTrainingFlow:
    def test_dictation_word_not_shown_question_shown(self, page, qapp):
        """Слово диктанта НЕ показывается на экране (диктант!), вопрос —
        крупно (ТЗ §4.4)."""
        mod = _start_training(page, qapp)
        first = mod.current
        page._scheduler.run_all()
        shown = page.task_label.text()
        if first.kind == "диктант":
            assert shown == ""
        else:
            assert shown == first.prompt
        # пройдём набор и найдём оба типа
        kinds_shown = []
        while mod.current is not None and mod.position <= len(mod.tasks):
            kinds_shown.append((mod.current.kind, page.task_label.text()))
            _type_word(page, mod.current.correct)
            _send(page)
            page._scheduler.run_all()
            if mod._finished:
                break
        assert {k for k, _ in kinds_shown} == {"диктант", "вопрос"}
        for kind, shown in kinds_shown:
            assert (shown == "") if kind == "диктант" else (shown != "")

    def test_empty_pin_hint_no_attempt(self, page, qapp, monkeypatch):
        """Пустой набор при добавлении — подсказка «одно слово» БЕЗ
        списания попытки (эталоны однословные, пробел не нужен)."""
        mod = _start_training(page, qapp)
        spoken = _say_log(page, monkeypatch)
        page._training_add(0)
        assert spoken == ["В ответе — одно слово"]
        assert mod._state[0]["attempts"] == []

    def test_wrong_letter_rejected(self, page, qapp, monkeypatch):
        """Не-буква (точки 3+6) — звук ошибки + фраза + сброс, ответ
        не тронут (паттерн тренажёра, П-24)."""
        mod = _start_training(page, qapp)
        _type_word(page, "Карло")
        page._training_add(100100)      # вне таблицы Брайля
        spoken = []
        monkeypatch.setattr(page.tts, "say",
                            lambda text: spoken.append(text))
        page._training_add(100100)
        assert spoken == ["Неправильно набрана буква"]
        # буквы таблицы — заглавные (экран как в тренажёре); ответ не тронут
        assert page.text().upper() == "КАРЛО"

    def test_backspace_and_clear(self, page, qapp, monkeypatch):
        """Backspace — удалить последнюю букву; Esc — очистить ответ
        (озвучено)."""
        mod = _start_training(page, qapp)
        _type_word(page, "Карло")
        press(page, Qt.Key.Key_Backspace, "", NO)
        assert page.text().upper() == "КАРЛ"
        press(page, Qt.Key.Key_Escape, "", NO)
        assert page.text() == ""
        spoken = []
        monkeypatch.setattr(page.tts, "say",
                            lambda text: spoken.append(text))
        press(page, Qt.Key.Key_Escape, "", NO)
        assert spoken == ["Ответ очищен"]

    def test_period_repeats_task_without_spending(self, page, qapp,
                                                  monkeypatch):
        """«.» повторяет озвучку задания, попытку не списывает (ТЗ §4.6)."""
        mod = _start_training(page, qapp)
        spoken = _say_log(page, monkeypatch)
        press(page, Qt.Key.Key_Period, ".", KP)
        assert spoken == [mod.current.speech]
        assert mod._state[0]["attempts"] == []

    def test_submit_saves_with_subject(self, page, qapp):
        """Полный проход: результаты в task_* с subject выбранного
        предмета (ТЗ §4.7) — через заглушку save_task_result."""
        mod = _start_training(page, qapp)
        while not mod._finished:
            _type_word(page, mod.current.correct)
            _send(page)
            page._scheduler.run_all()
        saved = page._saved
        assert saved, "результат не сохранён"
        result = saved[-1]
        assert result["subject"] == "литература"
        assert result["topic"] == "Буратино"
        assert result["total"] == len(_LIT)
        assert result["grade"] == 5 and result["completed"] is True

    def test_leave_page_stops_training(self, page, qapp):
        """«← В меню» в тренировке — stop() (completed=false) и выход;
        повторный выход безопасен (stop идемпотентен, но навигация
        повторяется)."""
        nav = []
        page._navigate = lambda name, **kw: nav.append(name)
        _start_training(page, qapp)
        from PySide6.QtWidgets import QPushButton
        back = page.findChild(QPushButton, "backButton")
        back.click()
        assert nav == ["menu"]
        # после stop повторный выход безопасен
        page._leave_page()
        assert nav == ["menu", "menu"]

    def test_hide_event_resets_visit(self, page, qapp):
        """Уход со экрана сбрасывает визит: следующий вход спросит код
        заново (как в math)."""
        _start_training(page, qapp)
        page.hideEvent(QHideEvent())
        assert page._module is None
        assert page._student_id is None
        assert page._subject is None


# ── Навигация и доступность ────────────────────────────────────────

class TestNavigationAndAccessibility:
    def test_navigate_registers_page(self, qapp, monkeypatch):
        """MainWindow знает экран subjects (пункт меню «4. Предметы»)."""
        monkeypatch.setattr("audio.play_sound", lambda ref: None)
        monkeypatch.setattr("speech.tts.TTSWorker.say",
                            lambda self, text: None)
        from gui.main_window import MainWindow
        w = MainWindow()
        assert w.subjects_page is not None
        w.navigate("subjects")
        assert w.stack.currentWidget() is w.subjects_page

    def test_accessible_names(self, page):
        """Доступные имена: список выбора, код, задание, ответ (NVDA)."""
        assert page.choose_list.accessibleName() == "Список выбора"
        assert page.id_edit.accessibleName() == "Код ученика"
        assert page.task_label.accessibleName() == "Задание"
        assert page.result_label.accessibleName() == "Набранный ответ"
