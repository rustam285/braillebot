"""
gui/pages/trainer.py

Тренажёр: свободный набор и диктанты. Порт BrailleAppAdaptive.py:
та же клавиатурная state-machine (Tab/Space, три раскладки, контрольные
клавиши), но на Qt-событиях; блокирующие паузы заменены QTimer.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QStackedLayout,
    QVBoxLayout, QWidget,
)

from audio import play_sound, stop_all
from audio.sounds import sounds, S
from input_modes import InputHandler, ModeManager
from dictation import DictationModule
from recognition.braille_table import pin_to_char
from resources import letters, images, words_for_dict_lower
from database import StudentDB
from database.db_worker import DbTask, get_db_worker
from speech.tts import get_tts
from core.session import session
from core.logger import setup_logger
from config import config
from ..keys import neutral_name
from ..widgets import BrailleDotsWidget, WordView

logger = setup_logger(__name__)

# Единый лимит кода ученика: и поле ввода, и проверка (32 хватает для
# «Ученик N»; сверх длинных мусорных кодов в БД быть не должно)
STUDENT_CODE_MAX_LEN = 32


class TrainerPage(QWidget):
    """Один экран на оба режима: свободный набор и диктант."""

    def __init__(self, navigate, parent=None, mode: str = "free"):
        super().__init__(parent)
        self._navigate = navigate

        self.tts    = get_tts()
        self.db     = StudentDB()
        self.input  = InputHandler()
        self.modes  = ModeManager(self.tts)

        self.dictation_module: DictationModule | None = None
        self.waiting_for_student_id = False
        self.typed_id = ""

        # Ожидающийся старт диктанта (T-17): задача выполняется в фоновом
        # потоке БД; счётчик эпох отключает реакцию на устаревшие ответы
        # (ушли со страницы / сменили режим, пока БД отвечала)
        self._start_task: DbTask | None = None
        self._start_epoch = 0

        # QTimer-планировщик для диктанта: окно не замирает (AUDIT 3.7)
        self._scheduler = lambda delay_ms, fn: QTimer.singleShot(delay_ms, fn)

        # Отменяемый таймер подсказки «введите свой код» (раньше — singleShot,
        # который продолжал звучать после ухода со страницы)
        self._hint_timer = QTimer(self)
        self._hint_timer.setSingleShot(True)
        self._hint_timer.timeout.connect(
            lambda: play_sound(sounds[S.ENTER_CODE])
        )

        self._build_ui()
        self._apply_mode(mode)

    # ── UI ────────────────────────────────────────────────────────
    def _build_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 16, 24, 12)

        # Шапка: назад + режим
        header = QHBoxLayout()
        back = QPushButton("← В меню")
        back.setObjectName("backButton")
        # Без табуляционного фокуса: пробел в тренажёре переключает режим
        # свободный/диктант и не должен случайно нажимать эту кнопку
        back.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        back.clicked.connect(lambda: self._navigate("menu"))
        header.addWidget(back)
        header.addStretch(1)

        self.mode_label = QLabel()
        self.mode_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(self.mode_label, 1)
        header.addStretch(1)
        outer.addLayout(header)

        # Две внутренние «страницы»: основная и ввод кода ученика
        self.stack = QStackedLayout()
        outer.addLayout(self.stack, 1)

        # — Основная: точки слева, слово — в центре оставшейся площади ——
        # (точки не перекрывают набранный текст — важно для слабовидящих)
        main = QWidget()
        main_layout = QVBoxLayout(main)
        main_layout.setContentsMargins(0, 12, 0, 0)

        body = QHBoxLayout()
        body.addSpacing(24)

        self.dots = BrailleDotsWidget()
        self.dots.setMaximumWidth(420)
        body.addWidget(self.dots, 0, Qt.AlignmentFlag.AlignVCenter)

        self.word_view = WordView()
        self.word_view.set_image_paths(images)
        body.addWidget(self.word_view, 1)
        body.addSpacing(24)

        main_layout.addLayout(body, 1)

        self.hint_label = QLabel()
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)
        main_layout.addWidget(self.hint_label)

        self.stack.addWidget(main)

        # — Ввод кода ученика —————————————————————————————
        id_page = QWidget()
        id_layout = QVBoxLayout(id_page)
        id_layout.addStretch(2)
        prompt = QLabel("Введите код ученика:")
        prompt.setAlignment(Qt.AlignmentFlag.AlignCenter)
        prompt.setObjectName("promptLabel")
        pf = QFont()
        pf.setPointSizeF(16 * config.FONT_SCALE)
        pf.setBold(True)
        prompt.setFont(pf)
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
        self.id_edit.setMaxLength(STUDENT_CODE_MAX_LEN + 16)
        self.id_edit.returnPressed.connect(self._confirm_student_id)
        id_layout.addWidget(self.id_edit, 1)
        id_layout.addStretch(3)
        self.stack.addWidget(id_page)

        self._update_mode_label()
        self._update_hint()

        # Мелкий шрифт подсказок
        hf = QFont()
        hf.setPointSizeF(9 * config.FONT_SCALE)
        self.hint_label.setFont(hf)

    # ── Режимы ────────────────────────────────────────────────────
    def _apply_mode(self, mode: str):
        if mode == "dictation":
            self._enter_dictation_mode()
        else:
            self._enter_free_mode()

    def _enter_dictation_mode(self):
        session.mode = "dictation"
        self._invalidate_pending_start()
        self.waiting_for_student_id = True
        self.typed_id = ""
        self.id_edit.clear()
        self.stack.setCurrentIndex(1)
        self.id_edit.setFocus()
        play_sound(sounds[S.STOP_HINT])
        self._hint_timer.start(4000)
        self._update_mode_label()
        self._update_hint()

    def _enter_free_mode(self):
        session.mode = "free"
        self._invalidate_pending_start()
        if self.dictation_module is not None:
            self.dictation_module.shutdown()
        self.dictation_module = None
        session.student_id = None
        self.waiting_for_student_id = False
        self.stack.setCurrentIndex(0)
        self.clear_view()
        self._update_mode_label()
        self._update_hint()

    def _switch_mode(self):
        if session.mode == "free":
            self._enter_dictation_mode()
        else:
            self._enter_free_mode()

    def _update_mode_label(self):
        if self.waiting_for_student_id:
            self.mode_label.setText("Диктант — вход ученика")
        elif session.mode == "dictation":
            who = f" · {session.student_id}" if session.student_id else ""
            self.mode_label.setText(f"Режим диктанта{who}")
        else:
            self.mode_label.setText("Свободный набор")

    def _update_hint(self):
        # «.» в диктанте повторяет озвучку диктуемого слова (Этап 2,
        # ТЗ §1), в свободном наборе читает набранное слово;
        # «Отправить слово» — только в диктанте (Д-21)
        period = ("повторить слово" if session.mode == "dictation"
                  else "прослушать слово")
        if self.modes.name == "horizontal":
            self.hint_label.setText(
                "Enter — добавить букву  |  Backspace — удалить  |  Esc — сбросить точки\n"
                f"G — прослушать букву  |  H — {period}  |  Tab — сменить раскладку"
                + self._submit_hint("  |  - (numpad) — отправить слово")
            )
        else:
            self.hint_label.setText(
                "Numpad + — добавить букву  |  Backspace — удалить  |  Esc — сбросить точки\n"
                f"Numpad Enter — прослушать букву  |  Numpad . — {period}  |  Tab — раскладка"
                + self._submit_hint("  |  Numpad − — отправить слово")
            )

    @staticmethod
    def _submit_hint(text: str) -> str:
        return text if session.mode == "dictation" else ""

    # ── View-протокол диктанта + очистка ──────────────────────────
    def clear_view(self):
        self.word_view.clear()
        self.input.reset()
        self.dots.clear_dots()

    # ── Ученик ────────────────────────────────────────────────────
    def _invalidate_pending_start(self):
        # Уход со страницы / смена режима делает ожидающийся старт
        # устаревшим: воркер задачу всё равно выполнит (и залогирует
        # ошибку, если она упадёт), но реакция GUI отключается
        self._start_epoch += 1
        self._start_task = None

    def _confirm_student_id(self):
        code = " ".join(self.id_edit.text().split())   # схлопнуть пробелы
        if not code:
            self.tts.say("Поле пустое. Введите код ученика")
            self.id_edit.setFocus()
            return
        if len(code) > STUDENT_CODE_MAX_LEN:
            self.tts.say(
                f"Код слишком длинный, не больше "
                f"{STUDENT_CODE_MAX_LEN} символов"
            )
            self.id_edit.setFocus()
            return
        if self._start_task is not None:
            return   # уже ждём ответа БД — повторный Enter ничего не меняет

        # Оба запроса — одной фоновой задачей (T-17): при недоступной БД
        # окно не замирает на connect_timeout, ответ приходит сигналами
        self._start_epoch += 1
        epoch = self._start_epoch

        def _load():
            self.db.ensure_student(code)
            return self.db.get_student_progress(code)

        task = get_db_worker().submit(_load)
        self._start_task = task
        task.done.connect(
            lambda progress: self._dictation_started(epoch, code, progress)
        )
        task.failed.connect(
            lambda msg: self._dictation_start_failed(epoch, msg)
        )

    def _dictation_started(self, epoch: int, code: str, progress: dict):
        if epoch != self._start_epoch:
            return   # ответ пришёл после ухода со страницы — игнорируем
        self._start_task = None
        try:
            module = DictationModule(
                code, self.db, view=self, scheduler=self._scheduler,
                progress=progress,
            )
        except Exception:
            # Код ученика в лог не пишем (ФЗ-152) — только его длину
            logger.exception(
                "Не удалось начать диктант (длина кода %d)", len(code)
            )
            self._dictation_start_failed_ui()
            return
        session.student_id = code
        self.waiting_for_student_id = False
        self.stack.setCurrentIndex(0)
        self.dictation_module = module
        module.next_letter()
        self._update_mode_label()
        self._update_hint()

    def _dictation_start_failed(self, epoch: int, msg: str):
        if epoch != self._start_epoch:
            return
        self._start_task = None
        # Трейсбек уже залогирован воркером; код не пишем (ФЗ-152)
        logger.error("БД не ответила при старте диктанта: %s", msg)
        self._dictation_start_failed_ui()

    def _dictation_start_failed_ui(self):
        session.student_id = None
        self.waiting_for_student_id = True
        self.stack.setCurrentIndex(1)   # назад к полю ввода кода
        self.id_edit.selectAll()
        self.id_edit.setFocus()
        self.tts.say("Нет связи с базой данных. Попробуйте позже")

    # ── Операции со словом (порт reading/free_mode.py) ────────────
    def _add_letter(self, pin: int):
        if pin not in letters:
            # Комбинация точек — не буква (нет в таблице Брайля):
            # озвученная ошибка и сброс точек, ученик набирает заново.
            # Раньше нажатие «+» молча игнорировалось — для незрячего
            # тихий отказ неотличим от зависания
            play_sound(sounds[S.WRONG])       # «неправильно»
            self.tts.say("Неправильно набрана буква")
            self.input.reset()
            self.dots.clear_dots()
            return
        letters[pin].play_sound()
        self.word_view.append_letter(pin, pin_to_char(pin))

    def _preview_letter(self, pin: int):
        if pin == 0:
            self.tts.say("Точки не выбраны")
        elif pin in letters:
            letters[pin].play_sound()
        else:
            self.tts.say("Неизвестная комбинация")

    def _speak_word(self):
        text = self.word_text()
        if not text:
            self.tts.say("Слово пустое")
        elif text.lower() in words_for_dict_lower:
            play_sound(words_for_dict_lower[text.lower()])
        else:
            self.tts.say(text)

    def _listen_word(self):
        """«.» — прослушивание (Этап 2, ТЗ §1). В диктанте это повтор
        ОЗВУЧКИ диктуемого слова без списания попытки; в свободном
        наборе — чтение набранного слова (как раньше)."""
        if session.mode == "dictation" and self.dictation_module is not None:
            self.dictation_module.repeat_word()
        else:
            self._speak_word()

    def word_text(self) -> str:
        return self.word_view.text()

    def _submit_word(self):
        """Отправка слова на проверку — только в режиме диктанта (Д-21).

        В свободном наборе Numpad − ничего не делает: проверять слово
        нечем, а прослушать его уже можно (Numpad . / H). Раньше здесь
        было дублирующее прослушивание — оно сбивало учеников с толку.
        """
        if session.mode == "dictation" and self.dictation_module is not None:
            self.dictation_module.check_word(
                self.word_text().strip().lower()
            )
            self.clear_view()

    # ── Клавиатура ────────────────────────────────────────────────
    def keyPressEvent(self, event):
        if event.isAutoRepeat():
            event.ignore()
            return

        name = neutral_name(event)

        # Tab — смена раскладки (не во время ввода кода)
        if name == "tab" and not self.waiting_for_student_id:
            self.modes.cycle()
            session.input_mode = self.modes.name
            self.input.reset()
            self.dots.clear_dots()
            self._update_hint()
            return

        # Пробел — смена режима свободный/диктант
        if name == "space" and not self.waiting_for_student_id:
            self._switch_mode()
            return

        if self.waiting_for_student_id:
            return    # всё остальное вводится в QLineEdit

        # Брайлевские точки
        idx = self.input.press(name, self.modes.key_map)
        if idx is not None:
            self.dots.highlight(idx)
            return

        # Управляющие клавиши (как в BrailleAppAdaptive._on_keydown)
        is_hz = self.modes.name == "horizontal"
        if is_hz:
            if name == "enter":
                self._add_letter(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "backspace":
                self.word_view.pop_letter()
            elif name == "escape":
                self.input.reset(); self.dots.clear_dots()
            elif name == "g":
                self._preview_letter(self.input.pin)
            elif name == "h":
                self._listen_word()
            elif name == "kp_minus":
                self._submit_word()
        else:
            if name == "kp_enter":
                self._preview_letter(self.input.pin)
            elif name == "kp_plus":
                # Точки обязаны гаснуть и на экране: раньше сбрасывался
                # только pin (Д-19) — подсветка оставалась, и ученик думал,
                # что точки всё ещё набраны
                self._add_letter(self.input.pin); self.input.reset()
                self.dots.clear_dots()
            elif name == "kp_period":
                self._listen_word()
            elif name == "kp_minus":
                self._submit_word()
            elif name == "kp_0":
                self.clear_view()
            elif name == "backspace":
                self.word_view.pop_letter()
            elif name == "escape":
                self.input.reset(); self.dots.clear_dots()

    # ── Жизненный цикл страницы ───────────────────────────────────
    def hideEvent(self, event):
        # Уход с экрана глушит очередь звуков и отменяет будущие шаги
        # диктанта. Спонтанные Hide (сворачивание окна) НЕ глушат диктант:
        # shutdown() необратим, молча убивать диктант сворачиванием нельзя
        if not event.spontaneous():
            self._invalidate_pending_start()   # поздний ответ БД не стартует диктант
            if self.dictation_module is not None:
                self.dictation_module.shutdown()
            self._hint_timer.stop()
            stop_all()
        super().hideEvent(event)
