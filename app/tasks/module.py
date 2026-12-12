"""
tasks/module.py

Логика тренировки заданий (ТЗ Этапа 3 §2.3): очередь заданий, 3 попытки
на задание (модель этапа 2), счётчики, оценка 2..5, сохранение в
task_results/task_items/task_attempts.

Модуль не знает про GUI (как dictation/module.py): паузы выполняет
планировщик schedule(delay_ms, fn), внедряемый снаружи (в Qt —
QTimer.singleShot, в тестах — ручной сбор шагов); показ задания
делегируется колбеку on_task, возврат к выбору тренировки — on_finish.
Озвучка: задание из Task.speech, ответ ученика — числом/словом знака,
вердикт — .ogg «правильно»/«неправильно» + повтор задания после
неудачи (автоповтор, решение владельца этапа 2), после 3-й неудачи —
«Правильно: <ответ>».

Этап 4 (материалы предметов, ТЗ Этапа 4 §4): предмет (subject),
тема (topic) и фраза анонса (announce) передаются параметрами —
арифметика этапа 3 их не задаёт и сохраняет прежнее поведение; ответы
материалов — слова: word_speech=True переключает эхо и «Правильно: …»
с посимвольной мат-озвучки на слово как есть (числа там не встречаются,
эталоны — одно слово из букв); решённость проверяется по ЛЮБОМУ эталону
(Task.accepted, компаратор этапа 2: регистр любой, «ё»≠«е»), в БД
пишется первый эталон (Task.correct).

Оценка — по формуле этапа 2 (core/answers.compute_grade): доля решённых
среди ОТВЕЧЕННЫХ (n = дан ответ или исчерпаны попытки, §4.3 обзора);
в БД total — весь набор (10), непоказанные задания сохраняются с
solved=false. Досрочный выход — completed=false; при n=0 результат
не сохраняется вовсе.
"""

from __future__ import annotations

import datetime
import time

from audio import play_sound
from audio.sounds import sounds, S
from core.answers import MAX_ATTEMPTS, compute_grade, is_correct
from database import StudentDB
from recognition.math_table import MATH_PHRASES
from speech.tts import TTSWorker, get_tts
from config import config
from .generator import Task

SUBJECT = "математика"      # task_results.subject


def _inline_schedule(delay_ms: int, fn):
    """Синхронный планировщик по умолчанию (автономный запуск без GUI)."""
    time.sleep(delay_ms / 1000)
    fn()


def answer_is_correct(user_answer: str, reference: str) -> bool:
    """Сверка ответа с эталоном задания (ТЗ §3): число — как целое
    (ведущие нули не наказываются: «08» = «8»); знак сравнения — единым
    компаратором core.answers (для знаков — прямое равенство)."""
    if reference.isdigit():
        try:
            return int(user_answer) == int(reference)
        except ValueError:
            return False
    return is_correct(user_answer, reference)


def _answer_speech(answer: str) -> str:
    """Ответ для TTS: число — цифрами целиком («15», SAPI читает
    «пятнадцать»); знак — словом из мат-таблицы («больше»)."""
    if answer.isdigit():
        return answer
    return " ".join(MATH_PHRASES.get(ch, ch) for ch in answer)


class TaskModule:
    """Одна тренировка: 10 заданий, 3 попытки на задание, оценка."""

    def __init__(self, student_id: str, grade: int, kind: str,
                 tasks: list[Task], db: StudentDB,
                 tts: TTSWorker | None = None, scheduler=None,
                 on_task=None, on_finish=None,
                 subject: str = SUBJECT, topic: str | None = None,
                 announce: str | None = None, word_speech: bool = False):
        self.student_id = student_id
        self.grade      = grade
        self.kind       = kind          # 'Примеры' | 'Сравнение'
        self.tasks      = tasks
        self.db         = db
        # Этап 4 (материалы предметов): subject в task_results, своя
        # тема и фраза анонса, ответы словами — арифметика этапа 3 не
        # задаёт их и ведёт себя как раньше
        self.subject    = subject
        self._custom_topic = topic
        self._announce     = announce
        self._word_speech  = word_speech
        self._alive     = True          # False после shutdown()
        base_scheduler = scheduler or _inline_schedule

        def _wrapped(delay_ms: int, fn):
            if not self._alive:
                return
            def _run():
                if self._alive:
                    fn()
            base_scheduler(delay_ms, _run)

        self._schedule = _wrapped
        self.tts       = tts if tts is not None else get_tts()
        self._on_task  = on_task        # показ задания на экране
        self._on_finish = on_finish     # цепочка отзвучала — к выбору
        self.today     = datetime.date.today().strftime("%Y-%m-%d")

        self._queue  = iter(tasks)
        self.current: Task | None = None
        self._attempts = 0             # неудачные попытки текущего задания
        self._flow     = 0             # +1 при завершении: гасит шаги (Д-24)
        self._finished = False

        # состояние набора: по индексу задания — попытки и решённость
        self._state: list[dict | None] = [None] * len(tasks)
        self._position = 0             # номер текущего задания (1..N)
        self._answered = 0             # n: дан ответ или исчерпаны попытки
        self._solved   = 0
        # ответ отправлен, вердикт ещё не прозвучал: второй Numpad −
        # в этой паузе не записывается фантомной попыткой (эхо ответа
        # уже звучит — ученик слышит, что ввод принят)
        self._awaiting_verdict = False
        self._pending_answer = ""

    # ── Свойства для экрана ────────────────────────────────────────
    @property
    def topic(self) -> str:
        """Тема тренировки в task_results (ТЗ §1). Этап 4: тема
        материалов передаётся явно (класс и вид к ней не пришиты)."""
        if self._custom_topic is not None:
            return self._custom_topic
        return f"{self.kind}, {self.grade} класс"

    @property
    def total(self) -> int:
        return len(self.tasks)

    @property
    def position(self) -> int:
        """Номер текущего задания, 1-based (для статуса «3 из 10»)."""
        return self._position

    # ── Запуск и показ заданий ─────────────────────────────────────
    def start(self):
        """Анонс тренировки и первое задание. Этап 4: материалы
        приходят со своей фразой анонса («Тема: …»), арифметика
        использует прежнюю («Тренировка: <вид>, <класс> класс»)."""
        if self._announce is not None:
            text = self._announce
        else:
            text = (f"Тренировка: {self.kind}, {self.grade} класс. "
                    f"{self.total} заданий")
        self.tts.say(text)
        self._schedule(config.DELAY_AFTER_SOUND, self._announce_next)

    def _announce_next(self):
        """Озвучивает следующее задание (шаг цепочки, защищён эпохой)."""
        if self._finished:
            return
        try:
            self.current = next(self._queue)
        except StopIteration:
            self._finish()
            return
        self._position  += 1
        self._attempts   = 0
        self._state[self._position - 1] = {
            "position": self._position, "prompt": self.current.prompt,
            "correct": self.current.correct,
            "solved_first": False, "solved": False, "attempts": [],
        }
        if self._on_task is not None:
            self._on_task(self.current)
        self.tts.say(self.current.speech)

    def repeat(self):
        """«.» — повтор озвучки задания БЕЗ списания попытки (ТЗ §2.3).
        Пустое состояние озвучивается (молчание = зависание, Д-9)."""
        if self.current is None:
            self.tts.say("Задание ещё не прозвучало")
            return
        self.tts.say(self.current.speech)

    def _say_text(self, answer: str) -> str:
        """Фраза ответа для TTS: материалы предметов (word_speech) —
        слово как есть; арифметика — число цифрами, знаки словами."""
        return answer if self._word_speech else _answer_speech(answer)

    # ── Проверка ответа ────────────────────────────────────────────
    def check_answer(self, answer: str):
        """Ответ ученика: эхо числом/словом знака, затем вердикт —
        шагом цепочки, чтобы эхо успело дозвучать (TTS прерывается)."""
        answer = answer.replace("⠼", "")    # цифровой знак не входит в ответ
        if self.current is None:
            self.tts.say("Задание ещё не прозвучало")
            return
        if not answer:
            # случайный Numpad − — не ошибка, но и не тишина
            self.tts.say("Наберите ответ")
            return
        if self._awaiting_verdict:
            return      # вердикт по предыдущему ответу ещё не прозвучал

        item = self._state[self._position - 1]
        item["attempts"].append(answer)
        if len(item["attempts"]) == 1:
            self._answered += 1          # n: первый ответ на это задание

        self._awaiting_verdict = True
        self._pending_answer = answer
        self.tts.say(self._say_text(answer))
        epoch = self._flow
        self._schedule(config.DELAY_REVEAL_WORD,
                       lambda: self._verdict(answer, epoch))

    def _verdict(self, answer: str, epoch: int):
        if self._flow != epoch or self.current is None:
            self._awaiting_verdict = False
            return                        # выход/завершение погасило шаг
        self._awaiting_verdict = False
        # Этап 4: решено по любому эталону (Task.accepted; пусто —
        # только correct, арифметика). Компаратор один — этап 2:
        # регистр любой, «ё» и «е» — разные буквы
        accepted = self.current.accepted or (self.current.correct,)
        if any(answer_is_correct(answer, ref) for ref in accepted):
            play_sound(sounds[S.RIGHT])
            item = self._state[self._position - 1]
            item["solved"] = True
            item["solved_first"] = len(item["attempts"]) == 1
            self._solved += 1
            self._close_item()
            # единый путь дальше: _announce_next сам увидит конец очереди
            # (StopIteration) и запустит завершение
            self._schedule(config.DELAY_AFTER_SOUND, self._announce_next)
        else:
            play_sound(sounds[S.WRONG])
            self._attempts += 1
            if self._attempts >= MAX_ATTEMPTS:
                # третья неудача: озвучиваем правильный ответ и идём
                # дальше (Этап 2, ТЗ §2.3)
                correct = self._say_text(self.current.correct)
                self._close_item()
                flow = self._flow
                self._schedule(config.DELAY_REVEAL_WORD,
                               lambda: self._say_answer(correct, flow))
                self._schedule(
                    config.DELAY_REVEAL_WORD + config.DELAY_AFTER_SOUND,
                    self._announce_next,
                )
            else:
                # автоповтор задания после неудачи (решение владельца
                # этапа 2); «.» — внеочередной повтор без списания
                speech = self.current.speech
                self._schedule(config.DELAY_REVEAL_WORD,
                               lambda: self._say_task(speech))

    def _say_answer(self, correct: str, flow: int):
        if self._flow == flow:
            self.tts.say(f"Правильно: {correct}")

    def _say_task(self, speech: str):
        if self._finished or self.current is None:
            return
        self.tts.say(speech)

    def _close_item(self):
        """Задание закрыто (решено или исчерпаны попытки): новое не
        начинается, пока не прозвучит следующий шаг цепочки."""
        self.current = None

    # ── Завершение ─────────────────────────────────────────────────
    def _finish(self):
        """Естественное завершение: все задания отвечены. Сохранение —
        сразу (не ждёт озвучки), затем оценка и фраза завершения
        (оценка первой — порядок этапа 2, одобрен владельцем)."""
        self._finished = True
        self._flow    += 1               # гасит запланированные шаги (Д-24)
        self.current   = None
        self._save(completed=True)
        grade = compute_grade(self._solved, self._answered)
        epoch = self._flow

        def _say_grade(grade=grade, epoch=epoch):
            if self._flow == epoch:
                self.tts.say(f"Ваша оценка {grade}")

        def _say_done(epoch=epoch):
            if self._flow == epoch:
                self.tts.say("Тренировка завершена")

        def _done(epoch=epoch):
            if self._flow == epoch and self._on_finish is not None:
                self._on_finish()

        self._schedule(config.DELAY_REVEAL_WORD, _say_grade)
        self._schedule(
            config.DELAY_REVEAL_WORD + config.DELAY_AFTER_SOUND, _say_done)
        self._schedule(
            config.DELAY_REVEAL_WORD + 2 * config.DELAY_AFTER_SOUND, _done)

    def stop(self):
        """Досрочный выход («← В меню», ТЗ §2.3): сохраняет с
        completed=false при n>0 (непоказанные задания — solved=false),
        оценка по отвечённым; при n=0 не сохраняется. Одна фраза вместо
        цепочки — экран уходит в меню, отложенные шаги погасятся.
        Отправленный, но ещё не оцененный ответ (пауза между эхом и
        вердиктом) оценивается немедленно: ответ уже отправлен,
        решённость определяется ответом, а не моментом озвучки — иначе
        быстрый выход занижал оценку (Д-26)."""
        if self._finished:
            return
        if self._awaiting_verdict:
            self._awaiting_verdict = False
            self._verdict(self._pending_answer, self._flow)
            # запланированные _verdict'ом шаги (следующий анонс,
            # «Правильно: …») погасятся инкрементом flow ниже
        self._finished = True
        self._flow    += 1
        self.current   = None
        if self._answered == 0:
            self.tts.say("Тренировка прервана")
            return
        self._save(completed=False)
        grade = compute_grade(self._solved, self._answered)
        self.tts.say(f"Тренировка прервана. Ваша оценка {grade}")

    def shutdown(self):
        """Отменяет будущие шаги (уход со страницы / закрытие окна)."""
        self._alive = False

    # ── Сохранение ──────────────────────────────────────────────────
    def _save(self, completed: bool):
        if self._answered == 0:
            # n=0: результат не сохраняется вовсе (§4.3 обзора)
            return
        grade = compute_grade(self._solved, self._answered)
        items = []
        for i, task in enumerate(self.tasks):
            state = self._state[i]
            if state is None:
                # непоказанное задание остаётся в наборе (total — заданий
                # в наборе), попыток у него нет
                state = {"position": i + 1, "prompt": task.prompt,
                         "correct": task.correct, "solved_first": False,
                         "solved": False, "attempts": []}
            items.append(state)
        self.db.save_task_result(
            student_id=self.student_id,
            subject=self.subject,
            topic=self.topic,
            grade=grade,
            solved=self._solved,
            total=self.total,
            completed=completed,
            items=items,
        )
