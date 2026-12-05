"""
gui/pages/math.py

Экран «Математика»: свободный набор цифр и знаков точками Брайля в
математическом режиме распознавания (этап 1, ГОСТ Р 58511-2019) и
арифметические тренировки (этап 3): «Примеры» (ввод результата) и
«Сравнение» (ввод знака).

Вход на экран — озвученный выбор (стрелки + Enter): «Примеры» /
«Сравнение» / «Свободный набор». Код ученика для тренировок вводится
как в диктанте; класс берётся из профиля (students.class), при
отсутствии — озвученный диалог выбора класса (ТЗ Этапа 3 §5),
выбранный класс сохраняется в профиль.

Ввод ответа (ТЗ §3): число набирается цифрами ПОСЛЕ цифрового знака
⠼ (точки 3456) — цифра без знака даёт голосовую подсказку БЕЗ списания
попытки; знаки действий в ответ не вводятся; в сравнении ответ — один
знак < > = без цифрового знака. Ввод подтверждается `−` (numpad),
Backspace — удалить последнюю, Esc — очистить ответ, `.` — повторить
озвучку задания (не списывает попытку). Проверка ответа: ведущие нули
не наказываются («08» = «8»).

Служебные клавиши свободного набора — те же, что в буквах (§4.1):
+ / Enter — добавить символ, Backspace — удалить последний, Esc —
сброс точек, «.» — прослушать набранное, «−» — ничего не делает.
Пробела в математическом наборе нет: пустой набор при добавлении —
озвученная подсказка «Наберите точки» (решение этапа 0).
"""

from __future__ import annotations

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
from recognition.math_table import MATH_TABLE, MATH_PHRASES, math_speech
from speech.tts import get_tts
from database import StudentDB
from database.db_worker import DbTask, get_db_worker
from tasks import TaskModule, generate_comparison, generate_examples
from core.logger import setup_logger
from core.session import session
from config import config
from ..keys import neutral_name
from ..widgets import BrailleDotsWidget, ClassDialog, VoiceListWidget
from .trainer import STUDENT_CODE_MAX_LEN

logger = setup_logger(__name__)

# Классы арифметики (ТЗ Этапа 3 §2.1); диалог класса показывает их
MATH_GRADES = [1, 2, 3, 4]

# Пункты выбора на входе: 0 «Примеры», 1 «Сравнение», 2 «Свободный набор»
_KIND_EXAMPLES = "Примеры"
_KIND_COMPARISON = "Сравнение"


class MathPage(QWidget):
    """Выбор тренировки, свободный набор и сами тренировки."""

    POLL_MS = 100   # частота опроса матрицы герконов

    def __init__(self, navigate, parent=None):
        super().__init__(parent)
        self._navigate = navigate
        self.tts   = get_tts()
        self.db    = StudentDB()
        self.input = InputHandler()
        self.modes = ModeManager(self.tts)

        # Набранное: (pin, символ); в тренировке это ответ, в свободном
        # наборе — строка символов
        self.symbols: list[tuple[int, str]] = []

        self.reader: ArduinoReader | None = None

        # Состояние экрана: "choose" — выбор тренировки (вход на экран),
        # "free" — свободный набор, "id" — ввод кода ученика,
        # "training" — тренировка. По умолчанию "free": тесты этапа 1
        # работают со свободным набором напрямую; production-вход
        # всегда проходит showEvent → "choose"
        self.state = "free"

        # Ученик текущего визита: код спрашивается один раз за визит
        # (сбрасывается при уходе со экрана), обе тренировки его знают
        self._student_id: str | None = None
        self._pending_kind: str | None = None      # тренировка ждёт код
        self._module: TaskModule | None = None

        # Ожидающийся старт тренировки (T-17): класс приходит из БД
        # фоновой задачей; счётчик эпох гасит устаревшие ответы
        self._start_task: DbTask | None = None
        self._start_epoch = 0

        # QTimer-планировщик для тренировки: окно не замирает (как в
        # тренажёре); тесты подменяют на ручной сбор шагов
        self._scheduler = lambda delay_ms, fn: QTimer.singleShot(delay_ms, fn)

        self._build_ui()

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(self.POLL_MS)
        self.poll_timer.timeout.connect(self._poll)

        # Автопереподключение матрицы — таймер-ОБЪЕКТ (не singleShot),
        # чтобы ручное «Переподключить» могло его отменить через stop()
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

        title = QLabel("Математика")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tf = QFont()
        tf.setPointSizeF(16 * config.FONT_SCALE)
        tf.setBold(True)
        title.setFont(tf)
        header.addWidget(title, 1)
        header.addStretch(1)
        outer.addLayout(header)

        # Три внутренние страницы: выбор тренировки / работа / ввод кода
        self.stack = QStackedLayout()
        outer.addLayout(self.stack, 1)

        # — Выбор тренировки: озвученный список (стрелки + Enter) ——
        choose_page = QWidget()
        choose_layout = QVBoxLayout(choose_page)
        choose_layout.setContentsMargins(24, 8, 24, 8)
        choose_layout.addStretch(2)

        self.choose_label = QLabel("Выберите тренировку")
        self.choose_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cf = QFont()
        cf.setPointSizeF(18 * config.FONT_SCALE)
        cf.setBold(True)
        self.choose_label.setFont(cf)
        choose_layout.addWidget(self.choose_label)

        self.choose_list = VoiceListWidget()
        lf = QFont()
        lf.setPointSizeF(20 * config.FONT_SCALE)
        lf.setBold(True)
        self.choose_list.setFont(lf)
        self.choose_list.setMinimumHeight(240)
        self.choose_list.setAccessibleName("Выбор тренировки")
        for item in (_KIND_EXAMPLES, _KIND_COMPARISON, "Свободный набор"):
            self.choose_list.addItem(item)
        self.choose_list.itemActivated.connect(self._select_item)
        choose_layout.addWidget(self.choose_list, 1)

        choose_hint = QLabel(
            "Стрелки — выбор  |  Enter — подтвердить  |  Esc — в меню"
        )
        choose_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        choose_hint.setObjectName("hintLabel")
        hf = QFont()
        hf.setPointSizeF(9 * config.FONT_SCALE)
        choose_hint.setFont(hf)
        choose_layout.addWidget(choose_hint)
        choose_layout.addStretch(2)
        self.choose_page = choose_page
        self.stack.addWidget(choose_page)

        # — Работа: точки слева, крупный текст задания/ответа справа ——
        work_page = QWidget()
        work_layout = QVBoxLayout(work_page)
        work_layout.setContentsMargins(0, 12, 0, 0)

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
        self.task_label.setObjectName("mathTask")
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
        self.result_label.setObjectName("mathResult")
        self.result_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.result_label.setWordWrap(True)
        self.result_label.setMinimumHeight(120)
        self.result_label.setAccessibleName("Набранное число")
        rf = QFont()
        rf.setPointSizeF(40 * config.FONT_SCALE)
        rf.setBold(True)
        self.result_label.setFont(rf)
        text_column.addWidget(self.result_label)

        body.addLayout(text_column, 1)
        body.addSpacing(24)
        work_layout.addLayout(body, 1)

        self.hint_label = QLabel()
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)
        hf2 = QFont()
        hf2.setPointSizeF(9 * config.FONT_SCALE)
        self.hint_label.setFont(hf2)
        work_layout.addWidget(self.hint_label)

        footer = QHBoxLayout()
        self.status_label = QLabel("")
        self.status_label.setObjectName("hintLabel")
        footer.addWidget(self.status_label, 1)
        reconnect = QPushButton("Переподключить")
        reconnect.setAutoDefault(False)
        reconnect.clicked.connect(self.connect_arduino)
        footer.addWidget(reconnect)
        work_layout.addLayout(footer)

        self.work_page = work_page
        self.stack.addWidget(work_page)

        # — Ввод кода ученика ———————————————————————————————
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

        self._set_work_labels(False)
        self._update_hint()

    def _set_work_labels(self, training: bool):
        """Прогресс и текст задания — только в тренировке."""
        self.progress_label.setVisible(training)
        self.task_label.setVisible(training)

    def _update_hint(self):
        if self.state == "choose":
            self.hint_label.setText(
                "Стрелки — выбор  |  Enter — подтвердить  |  Esc — в меню"
            )
            return
        if self.state == "training" and self._module is not None:
            # Подсказка тренировки зависит от вида: цифры или знак
            add = ("добавить знак"
                   if self._module.kind == _KIND_COMPARISON
                   else "добавить цифру")
            if self.modes.name == "horizontal":
                self.hint_label.setText(
                    f"Enter — {add}  |  Backspace — удалить  |  "
                    "Esc — очистить ответ\n"
                    "G — прослушать символ  |  H — повторить задание  |  "
                    "Numpad − — отправить ответ  |  Tab — сменить раскладку"
                )
            else:
                self.hint_label.setText(
                    f"Numpad + — {add}  |  Backspace — удалить  |  "
                    "Esc — очистить ответ\n"
                    "Numpad Enter — прослушать символ  |  "
                    "Numpad . — повторить задание  |  "
                    "Numpad − — отправить ответ  |  Tab — раскладка"
                )
            return
        # Свободный набор — подсказки этапа 1 без изменений
        if self.modes.name == "horizontal":
            self.hint_label.setText(
                "Enter — добавить символ  |  Backspace — удалить  |  Esc — сбросить точки\n"
                "G — прослушать символ  |  H — прослушать набранное  |  Tab — сменить раскладку"
            )
        else:
            self.hint_label.setText(
                "Numpad + — добавить символ  |  Backspace — удалить  |  Esc — сбросить точки\n"
                "Numpad Enter — прослушать символ  |  Numpad . — прослушать набранное  |  Tab — раскладка"
            )

    # ── Состояния экрана ──────────────────────────────────────────
    def _enter_choose(self):
        """Вход/возврат к выбору тренировки: озвученный список."""
        self.state = "choose"
        # сброс без озвучки пункта: инструкцию говорим ниже, пункт
        # прозвучит при первом движении стрелки
        self.choose_list.blockSignals(True)
        self.choose_list.setCurrentRow(0)
        self.choose_list.blockSignals(False)
        self.stack.setCurrentWidget(self.stack.widget(0))
        self.input.reset()
        self.dots.clear_dots()
        self._module = None
        self._update_hint()
        self.choose_list.setFocus()
        self.tts.say(
            "Выберите тренировку: стрелки — выбор, Enter — подтвердить"
        )

    def _select_item(self, item):
        row = self.choose_list.row(item)
        if row == 2:
            self._enter_free()
            return
        self._pending_kind = (_KIND_EXAMPLES if row == 0
                              else _KIND_COMPARISON)
        if self._student_id is None:
            self._enter_id()
        else:
            self._fetch_class_and_launch()

    def _enter_free(self):
        """Свободный набор цифр и знаков (этап 1)."""
        self.state = "free"
        self._module = None
        self._pending_kind = None
        self.stack.setCurrentWidget(self.work_page)
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._set_work_labels(False)
        self._update_result()
        self._update_hint()
        self.tts.say("Свободный набор")

    def _enter_id(self):
        """Ввод кода ученика перед тренировкой (как в диктанте)."""
        self.state = "id"
        self.stack.setCurrentWidget(self.stack.widget(2))
        self.id_edit.clear()
        self.id_edit.setFocus()
        play_sound(sounds[S.ENTER_CODE])   # «введите свой код ученика»

    # ── Ученик и класс ─────────────────────────────────────────────
    def _invalidate_pending_start(self):
        # Уход со страницы делает ожидающийся старт устаревшим: воркер
        # задачу всё равно выполнит (и залогирует ошибку), реакция
        # GUI отключается
        self._start_epoch += 1
        self._start_task = None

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
        if self._start_task is not None:
            return   # уже ждём ответа БД — повторный Enter ничего не меняет

        # Оба запроса — одной фоновой задачей (T-17): при недоступной БД
        # окно не замирает, ответ приходит сигналами
        self._start_epoch += 1
        epoch = self._start_epoch

        def _load():
            self.db.ensure_student(code)
            return self.db.get_student_class(code)

        task = get_db_worker().submit(_load)
        self._start_task = task
        task.done.connect(
            lambda klass: self._student_ready(epoch, code, klass)
        )
        task.failed.connect(
            lambda msg: self._student_start_failed(epoch, msg)
        )

    def _student_ready(self, epoch: int, code: str, klass):
        if epoch != self._start_epoch:
            return   # ответ пришёл после ухода со страницы — игнорируем
        self._start_task = None
        self._student_id = code
        if klass in MATH_GRADES:
            self._launch_training(klass)
        else:
            self._ask_class(code)

    def _student_start_failed(self, epoch: int, msg: str):
        if epoch != self._start_epoch:
            return
        self._start_task = None
        # Трейсбек залогирован воркером; код не пишем (ФЗ-152)
        logger.error("БД не ответила при старте тренировки")
        self.tts.say("Нет связи с базой данных. Попробуйте позже")
        self.id_edit.selectAll()
        self.id_edit.setFocus()

    def _ask_class(self, code: str):
        """Класс не задан или вне 1..4 — озвученный диалог (ТЗ §5)."""
        dialog = ClassDialog(MATH_GRADES, tts=self.tts, parent=self)
        if not dialog.exec():
            self.tts.say("Класс не выбран")
            self._enter_choose()
            return
        klass = dialog.selected()
        # Выбранный класс сохраняется в профиль (учитель изменит в
        # админке); сохранение — фоновой задачей (T-17)
        get_db_worker().submit(
            lambda: self.db.update_student_class(code, klass)
        )
        self._launch_training(klass)

    # ── Тренировка ─────────────────────────────────────────────────
    def _fetch_class_and_launch(self):
        """Код уже известен — спрашиваем класс фоном и запускаем."""
        code = self._student_id
        self._start_epoch += 1
        epoch = self._start_epoch

        task = get_db_worker().submit(
            lambda: self.db.get_student_class(code)
        )
        self._start_task = task
        task.done.connect(
            lambda klass: self._student_ready(epoch, code, klass)
        )
        task.failed.connect(
            lambda msg: self._student_start_failed(epoch, msg)
        )

    def _launch_training(self, grade: int):
        kind = self._pending_kind or _KIND_EXAMPLES
        tasks = (generate_comparison(grade) if kind == _KIND_COMPARISON
                 else generate_examples(grade))
        self._module = TaskModule(
            self._student_id, grade, kind, tasks, self.db,
            tts=self.tts, scheduler=self._scheduler,
            on_task=self._show_task, on_finish=self._training_done,
        )
        self._pending_kind = None
        self.state = "training"
        self.stack.setCurrentWidget(self.work_page)
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._set_work_labels(True)
        self._show_training_labels()
        self._update_result()
        self._update_hint()
        self.setFocus()   # ввод ответа — точками с клавиатуры
        self._module.start()

    def _show_training_labels(self):
        module = self._module
        if module is None:
            return
        # позиция 0 — тренировка анонсируется, задания ещё не было
        self.progress_label.setText(
            f"Задание {module.position} из {module.total} · {module.topic}"
            if module.position else ""
        )
        self.task_label.setText("")

    def _show_task(self, task):
        """Колбек TaskModule: задание прозвучало — показать на экране."""
        module = self._module
        if module is None:
            return
        self.progress_label.setText(
            f"Задание {module.position} из {module.total} · {module.topic}"
        )
        self.task_label.setText(task.prompt)
        self._update_result()

    def _training_done(self):
        """Цепочка завершения отзвучала — обратно к выбору тренировки."""
        self._module = None
        self.symbols.clear()
        self._set_work_labels(False)
        self.progress_label.setText("")
        self.task_label.setText("")
        self._update_result()
        self._enter_choose()

    def _training_add(self, pin: int):
        """Добавление символа в ответ тренировки — гейт по ТЗ §3.

        Нарушения формата ответа (цифра без цифрового знака, знак
        действия в примере, второй знак в сравнении) озвучиваются
        подсказкой и НЕ списывают попытку: символ не добавляется."""
        if pin == 0:
            self.tts.say("Наберите точки")
            return
        symbol = MATH_TABLE.get(pin)
        if symbol is None:
            play_sound(sounds[S.WRONG])
            self.tts.say("Неправильно набрана буква")
            return
        is_comparison = (self._module is not None
                         and self._module.kind == _KIND_COMPARISON)
        if is_comparison:
            if symbol not in ("<", ">", "="):
                self.tts.say("Наберите знак сравнения")
                return
            if self.symbols:
                self.tts.say("Ответ — один знак")
                return
        else:
            if symbol == "⠼":
                # один цифровой знак на число (ответ — только число,
                # знаки действий не вводятся)
                if self.symbols:
                    self.tts.say("Цифровой знак уже набран")
                    return
            elif symbol.isdigit():
                if not self.symbols:
                    self.tts.say("Наберите цифровой знак перед числом")
                    return
            else:
                self.tts.say("В ответе — только число")
                return
        self.symbols.append((pin, symbol))
        self._update_result()
        self.tts.say(MATH_PHRASES[symbol])

    def _training_clear_answer(self):
        """Esc / Numpad 0: очистить ответ (озвучено — молчаливая
        пропажа набранного для незрячего как потеря)."""
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._update_result()
        self.tts.say("Ответ очищен")

    def _submit_answer(self):
        """Numpad −: отправить ответ на проверку (как слово в диктанте)."""
        if self._module is None:
            return
        answer = "".join(ch for _, ch in self.symbols).replace("⠼", "")
        self._module.check_answer(answer)
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._update_result()

    # ── Набранное ─────────────────────────────────────────────────
    def text(self) -> str:
        """Набранная строка символов (ответ тренировки / свободный набор)."""
        return "".join(ch for _, ch in self.symbols)

    def _update_result(self):
        self.result_label.setText(self.text())

    # ── Операции с набранным (общий путь pin для клавиатуры и матрицы)
    def _add_symbol(self, pin: int):
        """Добавить символ по pin-коду: Numpad + / Enter «Перкинса» и
        события матрицы герконов приходят сюда одним путём."""
        if self.state == "training":
            self._training_add(pin)
            return
        if pin == 0:
            # Пробела в мат-наборе не существует (решение этапа 0):
            # пустой набор ничего не добавляет — озвученная подсказка
            self.tts.say("Наберите точки")
            return
        symbol = MATH_TABLE.get(pin)
        if symbol is None:
            # Не-буква мат-режима: поведение как в буквах (П-24) —
            # звук ошибки + фраза + сброс точек; набор не трогаем
            play_sound(sounds[S.WRONG])
            self.tts.say("Неправильно набрана буква")
            self.dots.clear_dots()
            return
        self.symbols.append((pin, symbol))
        self._update_result()
        # Готовых .ogg для цифр нет — озвучка TTS («пять», «плюс», …)
        self.tts.say(MATH_PHRASES[symbol])

    def _pop_symbol(self):
        """Backspace — удалить последний символ (как в буквах)."""
        if self.symbols:
            self.symbols.pop()
            self._update_result()

    def _preview_symbol(self, pin: int):
        """Прослушать текущую комбинацию, не добавляя (Numpad Enter / G)."""
        if pin == 0:
            self.tts.say("Точки не выбраны")
            return
        symbol = MATH_TABLE.get(pin)
        if symbol is not None:
            self.tts.say(MATH_PHRASES[symbol])
        else:
            self.tts.say("Неизвестная комбинация")

    def _speak_typed(self):
        """Numpad . / H — прослушать набранное (свободный набор):
        число читается целиком (цифрами — SAPI озвучивает «15» как
        «пятнадцать»), знаки словами."""
        if not self.symbols:
            self.tts.say("Набор пустой")
            return
        self.tts.say(math_speech(self.text()))

    def _clear_all(self):
        """Numpad 0 — очистить набранное (свободный набор)."""
        self.symbols.clear()
        self.input.reset()
        self.dots.clear_dots()
        self._update_result()
        self.tts.say("Набор очищен")

    # ── Клавиатура ────────────────────────────────────────────────
    def keyPressEvent(self, event):
        if event.isAutoRepeat():
            event.ignore()
            return

        name = neutral_name(event)

        # Выбор тренировки: список в фокусе сам обрабатывает стрелки и
        # Enter; до страницы доходят остальные клавиши
        if self.state == "choose":
            if name == "escape":
                self._navigate("menu")
            return
        # Ввод кода ученика живёт в QLineEdit; Tab не переключает
        # раскладку, пока поле в фокусе (как в тренажёре)
        if self.state == "id":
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

        # Управляющие клавиши тренировки (ТЗ §3)
        if self.state == "training":
            self._training_keys(name)
            return

        # Свободный набор — служебные клавиши как в буквах; «−» ничего
        # не делает (отправка ответа — только в тренировке)
        is_hz = self.modes.name == "horizontal"
        if is_hz:
            if name == "enter":
                self._add_symbol(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "backspace":
                self._pop_symbol()
            elif name == "escape":
                self.input.reset(); self.dots.clear_dots()
            elif name == "g":
                self._preview_symbol(self.input.pin)
            elif name == "h":
                self._speak_typed()
        else:
            if name == "kp_enter":
                self._preview_symbol(self.input.pin)
            elif name == "kp_plus":
                self._add_symbol(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "kp_period":
                self._speak_typed()
            elif name == "kp_0":
                self._clear_all()
            elif name == "backspace":
                self._pop_symbol()
            elif name == "escape":
                self.input.reset(); self.dots.clear_dots()

    def _training_keys(self, name: str):
        """Служебные клавиши тренировки: Backspace — удалить, Esc —
        очистить ответ, `.` — повторить задание, `−` — отправить."""
        if self.modes.name == "horizontal":
            if name == "enter":
                self._add_symbol(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "backspace":
                self._pop_symbol()
            elif name == "escape":
                self._training_clear_answer()
            elif name == "g":
                self._preview_symbol(self.input.pin)
            elif name == "h":
                if self._module is not None:
                    self._module.repeat()
            elif name == "kp_minus":
                self._submit_answer()
        else:
            if name == "kp_enter":
                self._preview_symbol(self.input.pin)
            elif name == "kp_plus":
                self._add_symbol(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "kp_period":
                if self._module is not None:
                    self._module.repeat()
            elif name == "kp_0":
                self._training_clear_answer()
            elif name == "kp_minus":
                self._submit_answer()
            elif name == "backspace":
                self._pop_symbol()
            elif name == "escape":
                self._training_clear_answer()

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
        # Событие матрицы имеет смысл только в работе с набором
        # (свободный набор / тренировка): в выборе тренировки и вводе
        # кода набор ответа невозможен
        if self.state not in ("free", "training"):
            return
        # pin — десятичная запись битов (точка N -> 10^(N-1)); в строке
        # str(pin) слева оказывается СТАРШИЙ разряд (точка 6), а виджет
        # ждёт индекс 0 = точка 1, поэтому строку разворачиваем
        self.dots.set_pattern(str(pin).zfill(6)[::-1])
        # Событие матрицы идёт общим путём pin: распознавание в мат-режиме,
        # добавление символа и озвучка. Подсветка при валидном символе
        # остаётся зеркалом железа (магниты ещё поднесены), при не-букве
        # _add_symbol/_training_add гасит её сам (сброс отвергнутого набора)
        self._add_symbol(pin)

    # ── Жизненный цикл страницы ────────────────────────────────────
    def _leave_page(self):
        """«← В меню»: досрочный выход из тренировки — сохранить
        completed=false при отвечённых заданиях (ТЗ §2.3)."""
        if self._module is not None:
            self._module.stop()
        self._navigate("menu")

    def showEvent(self, event):
        self.connect_arduino()
        self.poll_timer.start()
        # Вход на экран — всегда выбор тренировки (свернуть/развернуть
        # окно — спонтанное событие, состояние не трогаем)
        if not event.spontaneous():
            self._enter_choose()
        super().showEvent(event)

    def hideEvent(self, event):
        self.poll_timer.stop()
        if self.reader:
            self.reader.close()
            self.reader = None
        if not event.spontaneous():
            # Уход со экрана завершает визит: тренировка прерывается
            # (stop сохранит completed=false, повторный вызов — пустой),
            # код ученика сбрасывается — следующий визит спросит заново
            self._invalidate_pending_start()
            if self._module is not None:
                self._module.stop()
                self._module.shutdown()
                self._module = None
            self._student_id = None
            self._pending_kind = None
        super().hideEvent(event)
