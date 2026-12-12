"""
gui/pages/subjects.py

Экран «Предметы» (ТЗ Этапа 4 §4): материалы по любым предметам,
загруженные учителем из Excel-шаблона в content_items. Ученик
выбирает предмет и тему из динамических списков и проходит до 10
заданий темы — диктант-слова и вопросы вперемешку; результаты
пишутся в task_* со subject выбранного предмета (единая модель
этапов 2–3: 3 попытки, «Правильно: <ответ>» после третьей неудачи,
оценка 2–5 по доле решённых).

Встроенный «Модуль диктантов» (пункт меню 2, русский язык по методике
обучения Брайлю) сюда не переезжает — экран показывает только
загруженные материалы (граница этапа).

Шаги ученика:
1. Класс — из профиля (students.class); если не задан — озвученный
   диалог выбора класса из тех, для которых есть материалы (этап 3,
   ClassDialog; выбор сохраняется в профиль). Материалов нет вообще —
   «Материалы ещё не загружены, попросите учителя» и возврат в меню;
   для класса ученика материалов нет — «Для вашего класса материалов
   нет» и возврат в меню.
2. Предмет — динамический список DISTINCT subject по классу
   (озвученный: стрелки + Enter, «.» — повторить); один предмет —
   автопереход: система называет предмет и сразу ведёт к темам
   (меньше шагов для незрячего).
3. Тема — озвученный список тем предмета и класса.
4. До 10 случайных заданий темы (меньше — все), типы перемешаны:
   «диктант» — озвучивается слово (TTS, готовых .ogg нет), ученик
   набирает его буквами; «вопрос» — озвучивается вопрос, ученик
   набирает ответ одним словом. Слово диктанта на экране НЕ
   показывается (диктант!), вопрос — крупно.
5. Проверка — компаратор этапа 2 (регистр любой, «ё»≠«е») по любому
   эталону из Task.accepted; после третьей неудачи — «Правильно:
   <ответ>»; `.` повторяет задание без списания попытки; «← В меню» —
   досрочный выход (completed=false).

Ввод — все 4 способа (§4.1): три клавиатурные раскладки и матрица
герконов (poll-цикл как на экране «Математика», протокол не меняется).
Служебные клавиши как в математике: Numpad +/Enter «Перкинса» —
добавить букву, Backspace — удалить последнюю, Esc/Numpad 0 — очистить
ответ, Numpad − — отправить, `.` — повторить задание, Numpad Enter —
прослушать набранную комбинацию. Пробел в ответе не нужен (эталоны —
одно слово, ТЗ §1): пустой набор при добавлении — подсказка «В ответе
— одно слово» без списания попытки.
"""

from __future__ import annotations

import random

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QStackedLayout,
    QVBoxLayout, QWidget,
)

from audio import play_sound
from audio.sounds import sounds, S
from input_modes import InputHandler, ModeManager
from input_modes.arduino_input import ArduinoReader
from recognition.braille_table import pin_to_char
from resources.loader import letters
from speech.tts import get_tts
from database import StudentDB
from database.db_worker import DbTask, get_db_worker
from content.parser import TASKS_PER_TOPIC, build_training_tasks
from tasks import TaskModule
from core.logger import setup_logger
from core.session import session
from config import config
from ..keys import neutral_name
from ..widgets import BrailleDotsWidget, ClassDialog, VoiceListWidget
from .trainer import STUDENT_CODE_MAX_LEN

logger = setup_logger(__name__)

# Состояния экрана: загрузка материалов → код ученика → предмет → тема →
# тренировка (state — строка для читаемости тестов, как в math.py)
_STATE_LOADING   = "loading"
_STATE_ID        = "id"
_STATE_SUBJECTS  = "subjects"
_STATE_TOPICS    = "topics"
_STATE_TRAINING  = "training"

_INSTRUCTION = "стрелки — выбор, Enter — подтвердить"


class SubjectsPage(QWidget):
    """Экран «Предметы»: выбор предмета/темы и тренировка материалов."""

    POLL_MS = 100   # частота опроса матрицы герконов

    def __init__(self, navigate, parent=None):
        super().__init__(parent)
        self._navigate = navigate
        self.tts   = get_tts()
        self.db    = StudentDB()
        self.input = InputHandler()
        self.modes = ModeManager(self.tts)

        # Набранный ответ тренировки: (pin, буква)
        self.symbols: list[tuple[int, str]] = []

        self.reader: ArduinoReader | None = None

        self.state = _STATE_LOADING

        # Данные текущего визита (сбрасываются при уходе со экрана)
        self._classes: list[int] = []          # классы с материалами
        self._student_id: str | None = None
        self._klass: int | None = None
        self._subject: str | None = None
        self._topics_list: list[str] = []      # темы выбранного предмета
        self._module: TaskModule | None = None

        # Ожидающиеся ответы БД (T-17): счётчик эпох гасит устаревшие
        self._pending: DbTask | None = None
        self._epoch = 0

        # Случайность выбора заданий темы (внедряется для тестов)
        self._rng = random.Random()

        # QTimer-планировщик цепочки тренировки: окно не замирает;
        # тесты подменяют на ручной сбор шагов (как в math.py)
        self._scheduler = lambda delay_ms, fn: QTimer.singleShot(delay_ms, fn)

        self._build_ui()

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(self.POLL_MS)
        self.poll_timer.timeout.connect(self._poll)

        # Автопереподключение матрицы — таймер-ОБЪЕКТ (не singleShot),
        # чтобы ручное «Переподключить» отменяло его через stop()
        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setSingleShot(True)
        self._reconnect_timer.timeout.connect(self._reconnect)
        self._reconnect_delay_ms = 2000

    # ── UI ────────────────────────────────────────────────────────
    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 16, 24, 12)

        header = QHBoxLayout()
        back = QPushButton("← В меню")
        back.setObjectName("backButton")
        # Без табуляционного фокуса: случайное нажатие не должно уводить
        # с экрана посреди набора (как в тренажёре и на матрице)
        back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        back.clicked.connect(self._leave_page)
        header.addWidget(back)
        header.addStretch(1)

        title = QLabel("Предметы")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tf = QFont()
        tf.setPointSizeF(16 * config.FONT_SCALE)
        tf.setBold(True)
        title.setFont(tf)
        header.addWidget(title, 1)
        header.addStretch(1)
        outer.addLayout(header)

        # Четыре внутренние страницы: загрузка / код / список / работа
        self.stack = QStackedLayout()
        outer.addLayout(self.stack, 1)

        # — Загрузка материалов ————————————————————————————
        loading_page = QWidget()
        loading_layout = QVBoxLayout(loading_page)
        loading_layout.addStretch(3)
        self.loading_label = QLabel("Загрузка материалов…")
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lf = QFont()
        lf.setPointSizeF(18 * config.FONT_SCALE)
        lf.setBold(True)
        self.loading_label.setFont(lf)
        loading_layout.addWidget(self.loading_label)
        loading_layout.addStretch(4)
        self.stack.addWidget(loading_page)

        # — Ввод кода ученика (как в диктанте и математике) ————
        id_page = QWidget()
        id_layout = QVBoxLayout(id_page)
        id_layout.addStretch(2)
        self._code_max = STUDENT_CODE_MAX_LEN
        prompt = QLabel("Введите код ученика:")
        prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        prompt.setObjectName("promptLabel")
        prf = QFont()
        prf.setPointSizeF(16 * config.FONT_SCALE)
        prf.setBold(True)
        prompt.setFont(prf)
        id_layout.addWidget(prompt)

        self.id_edit = QLineEdit()
        self.id_edit.setPlaceholderText("код ученика")
        self.id_edit.setMinimumHeight(56)
        ef = QFont()
        ef.setPointSizeF(14 * config.FONT_SCALE)
        self.id_edit.setFont(ef)
        self.id_edit.setAccessibleName("Код ученика")
        # Сознательно БОЛЬШЕ лимита проверки: молчаливое обрезание ввода
        # для незрячего ученика хуже, чем озвученный отказ веткой выше
        self.id_edit.setMaxLength(self._code_max + 16)
        self.id_edit.returnPressed.connect(self._confirm_student_id)
        id_layout.addWidget(self.id_edit, 1)
        id_layout.addStretch(3)
        self.stack.addWidget(id_page)

        # — Список выбора (предмет / тема) ———————————————————————
        list_page = QWidget()
        list_layout = QVBoxLayout(list_page)
        list_layout.setContentsMargins(24, 8, 24, 8)
        list_layout.addStretch(2)

        self.list_title = QLabel("Выберите предмет")
        self.list_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tf2 = QFont()
        tf2.setPointSizeF(18 * config.FONT_SCALE)
        tf2.setBold(True)
        self.list_title.setFont(tf2)
        list_layout.addWidget(self.list_title)

        self.choose_list = VoiceListWidget()
        lf2 = QFont()
        lf2.setPointSizeF(20 * config.FONT_SCALE)
        lf2.setBold(True)
        self.choose_list.setFont(lf2)
        self.choose_list.setMinimumHeight(240)
        self.choose_list.setAccessibleName("Список выбора")
        self.choose_list.itemActivated.connect(self._select_item)
        list_layout.addWidget(self.choose_list, 1)

        self.list_hint = QLabel(
            "Стрелки — выбор  |  Enter — подтвердить  |  "
            "Numpad . — повторить  |  Esc — в меню"
        )
        self.list_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.list_hint.setObjectName("hintLabel")
        hf = QFont()
        hf.setPointSizeF(9 * config.FONT_SCALE)
        self.list_hint.setFont(hf)
        list_layout.addWidget(self.list_hint)
        list_layout.addStretch(2)
        self.stack.addWidget(list_page)

        # — Тренировка: точки слева, задание и ответ справа ————————
        training_page = QWidget()
        training_layout = QVBoxLayout(training_page)
        training_layout.setContentsMargins(0, 12, 0, 0)

        body = QHBoxLayout()
        body.addSpacing(24)

        self.dots = BrailleDotsWidget()
        self.dots.setMaximumWidth(420)
        body.addWidget(self.dots, 0, Qt.AlignmentFlag.AlignVCenter)

        text_column = QVBoxLayout()
        self.progress_label = QLabel("")
        self.progress_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.progress_label.setObjectName("hintLabel")
        pf = QFont()
        pf.setPointSizeF(11 * config.FONT_SCALE)
        self.progress_label.setFont(pf)
        text_column.addWidget(self.progress_label)

        self.task_label = QLabel("")
        self.task_label.setObjectName("subjectTask")
        self.task_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.task_label.setWordWrap(True)
        self.task_label.setMinimumHeight(80)
        self.task_label.setAccessibleName("Задание")
        tkf = QFont()
        tkf.setPointSizeF(26 * config.FONT_SCALE)
        tkf.setBold(True)
        self.task_label.setFont(tkf)
        text_column.addWidget(self.task_label)

        self.result_label = QLabel("")
        self.result_label.setObjectName("subjectResult")
        self.result_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_label.setWordWrap(True)
        self.result_label.setMinimumHeight(120)
        self.result_label.setAccessibleName("Набранный ответ")
        rf = QFont()
        rf.setPointSizeF(40 * config.FONT_SCALE)
        rf.setBold(True)
        self.result_label.setFont(rf)
        text_column.addWidget(self.result_label)

        body.addLayout(text_column, 1)
        body.addSpacing(24)
        training_layout.addLayout(body, 1)

        self.hint_label = QLabel()
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)
        hf2 = QFont()
        hf2.setPointSizeF(9 * config.FONT_SCALE)
        self.hint_label.setFont(hf2)
        training_layout.addWidget(self.hint_label)

        footer = QHBoxLayout()
        self.status_label = QLabel("")
        self.status_label.setObjectName("hintLabel")
        footer.addWidget(self.status_label, 1)
        reconnect = QPushButton("Переподключить")
        reconnect.setAutoDefault(False)
        reconnect.clicked.connect(self.connect_arduino)
        footer.addWidget(reconnect)
        training_layout.addLayout(footer)

        self.stack.addWidget(training_page)
        self._update_hint()

    def _update_hint(self):
        """Подсказка тренировки — по активной раскладке (как в math.py)."""
        if self.modes.name == "horizontal":
            self.hint_label.setText(
                "Enter — добавить букву  |  Backspace — удалить  |  "
                "Esc — очистить ответ\n"
                "G — прослушать букву  |  H — повторить задание  |  "
                "Numpad − — отправить ответ  |  Tab — сменить раскладку"
            )
        else:
            self.hint_label.setText(
                "Numpad + — добавить букву  |  Backspace — удалить  |  "
                "Esc — очистить ответ\n"
                "Numpad Enter — прослушать букву  |  "
                "Numpad . — повторить задание  |  "
                "Numpad − — отправить ответ  |  Tab — раскладка"
            )

    # ── Поток: загрузка → код → класс → предметы → темы ────────────
    def _start_flow(self):
        """Вход на экран: есть ли материалы вообще → код ученика."""
        self.state = _STATE_LOADING
        self.stack.setCurrentIndex(0)
        self._klass = None
        self._subject = None
        self._topics_list = []
        self._module = None
        # Загрузка асинхронная: незрячему нужна озвучка, что экран жив
        self.tts.say("Загрузка материалов")
        self._epoch += 1
        epoch = self._epoch
        task = get_db_worker().submit(self.db.get_content_classes)
        self._pending = task
        task.done.connect(
            lambda classes: self._on_classes(epoch, classes))
        task.failed.connect(
            lambda msg: self._load_failed(epoch, msg))

    def _on_classes(self, epoch: int, classes):
        if epoch != self._epoch:
            return
        self._pending = None
        if not classes:
            self.tts.say("Материалы ещё не загружены, попросите учителя")
            self._navigate("menu")
            return
        self._classes = classes
        self._enter_id()

    def _load_failed(self, epoch: int, msg: str):
        if epoch != self._epoch:
            return
        self._pending = None
        # Трейсбек залогирован воркером; ученику — озвученная фраза
        logger.error("БД не ответила при работе с материалами")
        self.tts.say("Нет связи с базой данных. Попробуйте позже")
        self._navigate("menu")

    def _enter_id(self):
        """Ввод кода ученика (как в диктанте и на экране «Математика»)."""
        self.state = _STATE_ID
        self.stack.setCurrentIndex(1)
        self.id_edit.clear()
        self.id_edit.setFocus()
        play_sound(sounds[S.ENTER_CODE])   # «введите свой код ученика»

    def _confirm_student_id(self):
        code = " ".join(self.id_edit.text().split())   # схлопнуть пробелы
        if not code:
            self.tts.say("Поле пустое. Введите код ученика")
            self.id_edit.setFocus()
            return
        if len(code) > self._code_max:
            self.tts.say(
                f"Код слишком длинный, не больше {self._code_max} символов"
            )
            self.id_edit.setFocus()
            return
        if self._pending is not None:
            return   # уже ждём ответа БД — повторный Enter ничего не меняет

        # Оба запроса — одной фоновой задачей (T-17)
        self._epoch += 1
        epoch = self._epoch

        def _load():
            self.db.ensure_student(code)
            return self.db.get_student_class(code)

        task = get_db_worker().submit(_load)
        self._pending = task
        task.done.connect(
            lambda klass: self._student_ready(epoch, code, klass))
        task.failed.connect(
            lambda msg: self._student_failed(epoch, msg))

    def _student_ready(self, epoch: int, code: str, klass):
        if epoch != self._epoch:
            return   # ответ пришёл после ухода со страницы — игнорируем
        self._pending = None
        self._student_id = code
        if klass is not None and klass in self._classes:
            self._klass = klass
            self._load_subjects()
        elif klass is not None:
            # класс задан, но материалов для него нет (ТЗ §4.2)
            self.tts.say("Для вашего класса материалов нет")
            self._navigate("menu")
        else:
            self._ask_class(code)

    def _student_failed(self, epoch: int, msg: str):
        if epoch != self._epoch:
            return
        self._pending = None
        logger.error("БД не ответила при входе ученика")
        self.tts.say("Нет связи с базой данных. Попробуйте позже")
        self.id_edit.selectAll()
        self.id_edit.setFocus()

    def _ask_class(self, code: str):
        """Класс не задан — озвученный диалог выбора из классов с
        материалами (этап 3, ТЗ §4.1); выбор сохраняется в профиль."""
        dialog = ClassDialog(self._classes, tts=self.tts, parent=self)
        if not dialog.exec():
            self.tts.say("Класс не выбран")
            self._navigate("menu")
            return
        klass = dialog.selected()
        # Выбранный класс сохраняется в профиль (учитель изменит в
        # админке); сохранение — фоновой задачей (T-17)
        get_db_worker().submit(
            lambda: self.db.update_student_class(code, klass)
        )
        self._klass = klass
        self._load_subjects()

    # ── Предметы и темы ─────────────────────────────────────────────
    def _load_subjects(self):
        klass = self._klass
        self._epoch += 1
        epoch = self._epoch
        task = get_db_worker().submit(
            lambda: self.db.get_content_subjects(klass)
        )
        self._pending = task
        task.done.connect(
            lambda subjects: self._show_subjects(epoch, subjects))
        task.failed.connect(
            lambda msg: self._load_failed(epoch, msg))

    def _show_subjects(self, epoch: int, subjects):
        if epoch != self._epoch:
            return
        self._pending = None
        if not subjects:
            # материалы класса исчезли между шагами (учитель перегрузил
            # файл) — честное сообщение вместо пустого списка
            self.tts.say("Для вашего класса материалов нет")
            self._navigate("menu")
            return
        if len(subjects) == 1:
            # Один предмет — выбор не предлагается: система называет
            # предмет и сразу переходит к темам (меньше шагов для
            # незрячего, ТЗ §4.2)
            self._subject = subjects[0]
            self._load_topics(intro=f"Предмет: {subjects[0]}. ")
            return
        self._show_list(_STATE_SUBJECTS, "Выберите предмет", subjects,
                        f"Выберите предмет: {_INSTRUCTION}")

    def _load_topics(self, intro: str = ""):
        klass, subject = self._klass, self._subject
        self._epoch += 1
        epoch = self._epoch
        task = get_db_worker().submit(
            lambda: self.db.get_content_topics(klass, subject)
        )
        self._pending = task
        task.done.connect(
            lambda topics: self._show_topics(epoch, topics, intro))
        task.failed.connect(
            lambda msg: self._load_failed(epoch, msg))

    def _show_topics(self, epoch: int, topics, intro: str = ""):
        if epoch != self._epoch:
            return
        self._pending = None
        if not topics:
            self.tts.say("Для вашего класса материалов нет")
            self._navigate("menu")
            return
        self._topics_list = list(topics)
        self._show_list(_STATE_TOPICS, "Выберите тему", topics,
                        f"{intro}Выберите тему: {_INSTRUCTION}")

    def _show_list(self, state: str, title: str, items, instruction: str):
        """Озвученный список (стрелки + Enter); сброс без озвучки пункта:
        инструкцию говорим здесь, пункт прозвучит при первом движении
        стрелки (как в math.py)."""
        self.state = state
        self.list_title.setText(title)
        self.choose_list.blockSignals(True)
        self.choose_list.clear()
        for item in items:
            self.choose_list.addItem(item)
        self.choose_list.setCurrentRow(0)
        self.choose_list.blockSignals(False)
        self.stack.setCurrentIndex(2)
        self.choose_list.setFocus()
        self.tts.say(instruction)

    def _select_item(self, item):
        row = self.choose_list.row(item)
        text = self.choose_list.item(row).text()
        if self.state == _STATE_SUBJECTS:
            self._subject = text
            self._load_topics()
        elif self.state == _STATE_TOPICS:
            self._load_tasks(text)

    # ── Тренировка ──────────────────────────────────────────────────
    def _load_tasks(self, topic: str):
        """Задания темы — фоновой задачей: выборка + случайный набор."""
        klass, subject = self._klass, self._subject
        rng = self._rng
        self._epoch += 1
        epoch = self._epoch

        def _load():
            rows = self.db.get_content_tasks(klass, subject, topic)
            return build_training_tasks(rows, TASKS_PER_TOPIC, rng=rng)

        task = get_db_worker().submit(_load)
        self._pending = task
        task.done.connect(
            lambda tasks: self._start_training(epoch, topic, tasks))
        task.failed.connect(
            lambda msg: self._load_failed(epoch, msg))

    def _start_training(self, epoch: int, topic: str, tasks):
        if epoch != self._epoch:
            return
        self._pending = None
        if not tasks:
            self.tts.say("Для вашего класса материалов нет")
            self._navigate("menu")
            return
        self._module = TaskModule(
            self._student_id, self._klass, "", tasks, self.db,
            tts=self.tts, scheduler=self._scheduler,
            on_task=self._show_task, on_finish=self._training_done,
            subject=self._subject, topic=topic,
            announce=f"Тема: {topic}. {len(tasks)} заданий",
            word_speech=True,
        )
        self.state = _STATE_TRAINING
        self.stack.setCurrentIndex(3)
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._show_task_labels()
        self._update_result()
        self._update_hint()
        self.setFocus()   # ввод ответа — точками с клавиатуры
        self._module.start()

    def _show_task_labels(self):
        module = self._module
        if module is None:
            return
        # позиция 0 — тема анонсируется, задание ещё не прозвучало
        self.progress_label.setText(
            f"Задание {module.position} из {module.total} · {module.topic}"
            if module.position else ""
        )
        self.task_label.setText("")

    def _show_task(self, task):
        """Колбек TaskModule: задание прозвучало — показать на экране.
        Слово диктанта НЕ показывается (диктант! слабовидящий не должен
        видеть ответ), вопрос — крупно (ТЗ §4.4)."""
        module = self._module
        if module is None:
            return
        self.progress_label.setText(
            f"Задание {module.position} из {module.total} · {module.topic}"
        )
        self.task_label.setText(
            "" if task.kind == "диктант" else task.prompt)
        self._update_result()

    def _training_done(self):
        """Цепочка завершения отзвучала — обратно к списку тем того же
        предмета (ученик может пройти другую тему; предмет и класс уже
        выбраны — меньше шагов для незрячего)."""
        self._module = None
        self.symbols.clear()
        self._update_result()
        self._show_list(_STATE_TOPICS, "Выберите тему", self._topics_list,
                        f"Выберите тему: {_INSTRUCTION}")

    # ── Ответ тренировки (общий путь pin для клавиатуры и матрицы) ──
    def _training_add(self, pin: int):
        """Добавление буквы в ответ. Гейт по ТЗ §4.4: ответ — одно
        слово (эталоны однословные, §1), пробел не нужен — пустой
        набор даёт подсказку БЕЗ списания попытки; не-буква — звук +
        фраза + сброс точек (паттерн тренажёра, П-24)."""
        if pin == 0:
            self.tts.say("В ответе — одно слово")
            return
        if pin not in letters:
            play_sound(sounds[S.WRONG])
            self.tts.say("Неправильно набрана буква")
            return
        letters[pin].play_sound()
        self.symbols.append((pin, pin_to_char(pin)))
        self._update_result()

    def _pop_letter(self):
        """Backspace — удалить последнюю букву (как в буквах)."""
        if self.symbols:
            self.symbols.pop()
            self._update_result()

    def _preview_letter(self, pin: int):
        """Прослушать текущую комбинацию, не добавляя (Numpad Enter /
        G) — как в тренажёре: .ogg буквы или фраза про не-букву."""
        if pin == 0:
            self.tts.say("Точки не выбраны")
        elif pin in letters:
            letters[pin].play_sound()
        else:
            self.tts.say("Неизвестная комбинация")

    def _clear_answer(self):
        """Esc / Numpad 0: очистить ответ (озвучено — молчаливая пропажа
        набранного для незрячего как потеря)."""
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._update_result()
        self.tts.say("Ответ очищен")

    def _submit_answer(self):
        """Numpad −: отправить ответ на проверку (как слово в диктанте)."""
        if self._module is None:
            return
        answer = "".join(ch for _, ch in self.symbols)
        self._module.check_answer(answer)
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._update_result()

    def text(self) -> str:
        """Набранный ответ строкой (для тестов и озвучки)."""
        return "".join(ch for _, ch in self.symbols)

    def _update_result(self):
        self.result_label.setText(self.text())

    # ── Клавиатура ────────────────────────────────────────────────
    def keyPressEvent(self, event):
        if event.isAutoRepeat():
            event.ignore()
            return

        name = neutral_name(event)

        # Список выбора сам обрабатывает стрелки и Enter; до страницы
        # доходят «.» (повтор текущего пункта, ТЗ §4.2–4.3) и Esc
        if self.state in (_STATE_SUBJECTS, _STATE_TOPICS):
            if name == "kp_period":
                item = self.choose_list.currentItem()
                if item is not None:
                    self.tts.say(item.text())
                return
            if name == "escape":
                self._navigate("menu")
                return
            return
        # Ввод кода живёт в QLineEdit; загрузка не интерактивна
        if self.state in (_STATE_ID, _STATE_LOADING):
            return

        # Tab — смена раскладки (все три клавиатурные раскладки работают)
        if name == "tab":
            self.modes.cycle()
            session.input_mode = self.modes.name
            self.input.reset()
            self.dots.clear_dots()
            self._update_hint()
            return

        # Брайлевские точки
        idx = self.input.press(name, self.modes.key_map)
        if idx is not None:
            self.dots.highlight(idx)
            return

        # Служебные клавиши тренировки — как в математике (ТЗ §4.6)
        if self.state == _STATE_TRAINING:
            self._training_keys(name)

    def _training_keys(self, name: str):
        if self.modes.name == "horizontal":
            if name == "enter":
                self._training_add(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "backspace":
                self._pop_letter()
            elif name == "escape":
                self._clear_answer()
            elif name == "g":
                self._preview_letter(self.input.pin)
            elif name == "h":
                if self._module is not None:
                    self._module.repeat()
            elif name == "kp_minus":
                self._submit_answer()
        else:
            if name == "kp_enter":
                self._preview_letter(self.input.pin)
            elif name == "kp_plus":
                self._training_add(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "kp_period":
                if self._module is not None:
                    self._module.repeat()
            elif name == "kp_0":
                self._clear_answer()
            elif name == "kp_minus":
                self._submit_answer()
            elif name == "backspace":
                self._pop_letter()
            elif name == "escape":
                self._clear_answer()

    # ── Матрица герконов (4-й способ ввода) ───────────────────────
    def connect_arduino(self):
        self._reconnect_timer.stop()   # отменить зависший автоповтор
        if self.reader:
            self.reader.close()
            self.reader = None
        self.reader = ArduinoReader()   # автопоиск порта, fallback COM3
        if self.reader.connected:
            self.status_label.setText(
                f"Матрица подключена · {config.ARDUINO_BAUD_RATE} бод"
            )
        else:
            self.status_label.setText(
                "Arduino не найдена — проверьте USB-подключение (драйвер CH340)"
            )

    def _on_disconnected(self):
        # _poll зовёт этот метод каждые 100 мс: текст меняем только
        # при изменении, переподключение планируем один раз
        text = "Матрица отключена — проверьте USB-кабель"
        if self.status_label.text() != text:
            self.status_label.setText(text)
        if self.isVisible() and not self._reconnect_timer.isActive():
            self._reconnect_timer.start(self._reconnect_delay_ms)

    def _reconnect(self):
        if not self.isVisible():
            return
        self.connect_arduino()
        if self.reader and self.reader.connected:
            self._reconnect_delay_ms = 2000      # снова быстрый retry
        else:
            # нарастающий интервал: сканирование COM-портов не должно
            # дёргать GUI-поток каждые 2 с бесконечно
            self._reconnect_delay_ms = min(self._reconnect_delay_ms * 2, 8000)
            self._on_disconnected()

    def _poll(self):
        if not self.reader or not self.reader.connected:
            self._on_disconnected()
            return
        result = self.reader.read()
        if result is None:
            return
        pin, _letter = result
        # Событие матрицы имеет смысл только в тренировке: в списках,
        # вводе кода и загрузке набор ответа невозможен
        if self.state != _STATE_TRAINING:
            return
        # pin — десятичная запись битов (точка N -> 10^(N-1)); в строке
        # str(pin) слева СТАРШИЙ разряд (точка 6), а виджет ждёт индекс
        # 0 = точка 1, поэтому строку разворачиваем (как в math.py)
        self.dots.set_pattern(str(pin).zfill(6)[::-1])
        self._training_add(pin)

    # ── Жизненный цикл страницы ────────────────────────────────────
    def _leave_page(self):
        """«← В меню»: досрочный выход из тренировки — сохранить
        completed=false при отвеченных заданиях (как в математике)."""
        if self._module is not None:
            self._module.stop()
        self._navigate("menu")

    def showEvent(self, event):
        self.connect_arduino()
        self.poll_timer.start()
        # Вход на экран — всегда с загрузки материалов (свернуть/
        # развернуть окно — спонтанное событие, состояние не трогаем)
        if not event.spontaneous():
            self._start_flow()
        super().showEvent(event)

    def hideEvent(self, event):
        self.poll_timer.stop()
        if self.reader:
            self.reader.close()
            self.reader = None
        if not event.spontaneous():
            # Уход со экрана завершает визит: тренировка прерывается
            # (stop сохранит completed=false, повторный вызов — пустой),
            # ждущие ответы БД гасятся, всё выбранное сбрасывается —
            # следующий визит начнётся с загрузки
            self._epoch += 1
            self._pending = None
            if self._module is not None:
                self._module.stop()
                self._module.shutdown()
                self._module = None
            self._student_id = None
            self._klass = None
            self._subject = None
            self._topics_list = []
        super().hideEvent(event)
