"""
dictation/module.py

Логика диктанта: очередь диктантов и слов, оценивание, сохранение
результатов в БД.

Модуль не знает ни про GUI, ни про аудио-бэкенд:
- очистку экрана делегирует объекту view (достаточно метода clear_view);
- отсрочки между объявлениями выполняет планировщик schedule(delay_ms, fn),
  внедряемый снаружи: в Qt это QTimer.singleShot (окно не замирает),
  в тестах — ручной сбор шагов. По умолчанию — синхронная пауза.
"""

import datetime
import time

from audio import play_sound
from audio.sounds import sounds, S
from core.answers import MAX_ATTEMPTS, compute_grade, is_correct
from dictionaries import letter_code_map
from resources.loader import words_for_dict, letters
from database import StudentDB
from speech.tts import TTSWorker, get_tts
from config import config
from .queue_builder import build_word_list, get_available_dictations


def _inline_schedule(delay_ms: int, fn):
    """Синхронный планировщик по умолчанию (автономный запуск без GUI)."""
    time.sleep(delay_ms / 1000)
    fn()


class DictationModule:
    def __init__(self, student_id: str, db: StudentDB,
                 view=None, scheduler=None, progress: dict | None = None,
                 tts: TTSWorker | None = None):
        self.student_id  = student_id
        self.db          = db
        self.view        = view
        self._alive = True    # False после shutdown(): коллбеки не выполняются
        base_scheduler = scheduler or _inline_schedule

        def _wrapped_schedule(delay_ms: int, fn):
            if not self._alive:
                return
            def _run():
                if self._alive:
                    fn()
            base_scheduler(delay_ms, _run)

        self._schedule = _wrapped_schedule
        self.today       = datetime.date.today().strftime("%Y-%m-%d")  # ISO: корректная сортировка и единый формат с БД
        # Единый TTSWorker на приложение (T-18): свой воркер у диктанта
        # говорил поверх воркера тренажёра
        self.tts         = tts if tts is not None else get_tts()

        # Прогресс передан заранее (T-17): GUI загрузил его фоновой
        # задачей вместе с ensure_student — второго блокирующего
        # запроса при старте диктанта нет
        self._load_progress(progress)

        self.current_letter: str | None = None
        self.current_word:   str | None = None
        self._word_epoch     = 0   # счётчик слов: отменяет устаревшие таймеры
        # Этап 2: 3 попытки на слово, счётчики результата и отмена
        # запланированных шагов цепочки при завершении
        self._attempts       = 0   # неудачные попытки текущего слова (0..2)
        # открытое (не решённое и не исчерпанное) слово: «стоп» при нём —
        # досрочный выход (completed = false)
        self._words_pending  = False
        self._result_grade_announced = False   # оценка диктанта уже озвучена
        self._flow           = 0   # +1 в _finish(): гасит шаги цепочки
        self.word_queue                 = None
        self.words_history: list        = []
        self._current_result: dict | None = None

        self.dictation_queue = iter(
            get_available_dictations(
                set(self.student_data[self.student_id].get(self.today, {}).keys())
            )
        )

    # ── TTS ───────────────────────────────────────────────────────
    def say_phrase(self, phrase: str):
        self.tts.say(phrase)

    # ── Прогресс ─────────────────────────────────────────────────
    def _load_progress(self, progress: dict | None):
        self.student_data = {
            self.student_id: progress if progress is not None
            else self.db.get_student_progress(self.student_id)
        }
        self.student_data[self.student_id].setdefault(self.today, {})

    def _save_current_dictation(self):
        if self.current_letter is None or self._current_result is None:
            return
        result = self._current_result
        if result["words"] == 0:
            # Этап 2, ТЗ §1: досрочный выход до первого ответа — при n = 0
            # результат не сохраняется (диктант останется доступным сегодня)
            self._current_result = None
            return
        grade = self._result_grade(result)
        self.db.save_result(
            student_id     = self.student_id,
            dictation_name = self.current_letter,
            errors         = result["errors"],
            mistakes       = result["mistakes"],
            grade          = grade,
            unsolved       = result["unsolved"],
            completed      = result["completed"],
        )
        self.student_data[self.student_id][self.today][self.current_letter] = (
            self._current_result.copy()
        )
        self._current_result = None

    @staticmethod
    def _result_grade(result: dict) -> int:
        """Оценка 2..5 (ТЗ §2): c = решено = n − unsolved, пороги 90/70/50."""
        return compute_grade(result["words"] - result["unsolved"],
                             result["words"])

    # ── Навигация ─────────────────────────────────────────────────
    def clear_win(self):
        if self.view is not None:
            self.view.clear_view()

    def _begin_words(self, words: list):
        self.word_queue = iter(words)
        self.next_word()

    def next_letter(self):
        self._save_current_dictation()
        try:
            self.current_letter  = next(self.dictation_queue)
            words                = build_word_list(
                self.current_letter, self.words_history
            )
            # Этап 2: оценка не хранится в результате — вычисляется по
            # words/unsolved на сохранении; completed=False только при
            # досрочном выходе («стоп» на открытом слове)
            self._current_result = {"errors": 0, "mistakes": [], "unsolved": 0,
                                    "words": 0, "completed": True}
            self._result_grade_announced = False
            flow = self._flow

            if self.current_letter == "Начальный диктант":
                play_sound(sounds[S.ANNOUNCE_INIT])
                self._schedule(
                    config.DELAY_INITIAL_DICTATION,
                    lambda: self._start_words(words, flow),
                )
            else:
                play_sound(sounds[S.ANNOUNCE_LETTER])
                letter_pin = letter_code_map[self.current_letter.lower()]

                def _announce_letter(flow=flow):
                    if self._flow == flow:
                        letters[letter_pin].play_sound()
                        self._begin_words(words)

                self._schedule(
                    config.DELAY_LETTER_ANNOUNCEMENT, _announce_letter
                )

        except StopIteration:
            self._finish()

    def _start_words(self, words: list, flow: int):
        # «стоп» до начала слов отменяет старт (Д-24): раньше слова
        # начинали зачитываться уже после «диктант завершён»
        if self._flow == flow:
            self._begin_words(words)

    def _finish(self):
        self.clear_win()
        play_sound(sounds[S.DONE])
        # Этап 2: завершение гасит запланированные шаги цепочки (повтор
        # слова после неудачи, «Правильно: …», «Ваша оценка N», переход к
        # следующему слову/диктанту) — раньше они могли прозвучать после
        # «диктант завершён»
        self._flow           += 1
        self._words_pending   = False
        self.current_letter   = None
        self.current_word     = None
        self._current_result  = None
        self.word_queue       = None

    def shutdown(self):
        """Отменяет будущие шаги диктанта (вызывается при уходе со страницы)."""
        self._alive = False

    def next_word(self):
        if self.word_queue is None:
            self.next_letter()
            return
        try:
            word = next(self.word_queue)
            self.current_word = word
            self._attempts    = 0
            self._words_pending = True
            self._word_epoch += 1
            epoch = self._word_epoch
            flow  = self._flow

            def _say_word_command(word=word, epoch=epoch, flow=flow):
                if self._word_epoch != epoch or self._flow != flow:
                    return   # слово уже отвечено/повторено, либо «стоп» (Д-24)
                play_sound(sounds[S.TYPE_WORD])
                def _play(word=word, epoch=epoch, flow=flow):
                    if (self._word_epoch == epoch and self._flow == flow
                            and word in words_for_dict):
                        play_sound(words_for_dict[word])
                self._schedule(config.DELAY_BEFORE_WORD, _play)

            self._schedule(config.DELAY_AFTER_SOUND, _say_word_command)

        except StopIteration:
            # все слова диктанта зачитаны и отвечены: оценка озвучивается
            # сразу после результата последнего слова (Этап 2, ТЗ §2),
            # следующий диктант — после паузы, чтобы фраза дозвучала
            self._finish_dictation()

    def _finish_dictation(self):
        """Конец одного диктанта (все слова отвечены): «Ваша оценка N»
        и переход к следующему диктанту цепочки."""
        result = self._current_result
        # диктант без единого слова: оценивать нечего (n = 0 — результат
        # не сохраняется и не оценивается)
        grade = self._result_grade(result) if result and result["words"] else None
        epoch = self._flow

        if grade is not None:
            def _say_grade(grade=grade, epoch=epoch):
                if self._flow == epoch:
                    self.say_phrase(f"Ваша оценка {grade}")
                    self._result_grade_announced = True

            self._schedule(config.DELAY_REVEAL_WORD, _say_grade)
        self._schedule(
            config.DELAY_REVEAL_WORD + config.DELAY_AFTER_SOUND,
            lambda: self._continue_chain(epoch),
        )

    def _continue_chain(self, epoch):
        # «стоп» успел завершить диктант — цепочку не продолжаем
        if self._flow == epoch and self._current_result is not None:
            self.next_letter()

    def repeat_word(self):
        """Повтор озвучки текущего слова по «.» — без списания попытки
        (Этап 2, ТЗ §1). Отложенный анонс слова отменяется — повтор не
        дублируется; пустое состояние озвучивается (Д-9: молчание для
        незрячего неотличимо от зависания)."""
        word = self.current_word
        if not word:
            self.say_phrase("Слово ещё не прозвучало")
            return
        self._word_epoch += 1
        if word in words_for_dict:
            play_sound(words_for_dict[word])
        else:
            self.say_phrase(word)

    def check_word(self, user_word: str):
        if user_word.lower() == "стоп":
            self._stop()
            return

        if not self.current_word:
            return                    # слово ещё не объявлено — тишина
        if not user_word:
            # Случайный Numpad − — не ошибка, но и не тишина
            # (для незрячего тихий отказ равен зависанию)
            play_sound(sounds[S.TYPE_WORD])   # «наберите слово»
            return

        result = self._current_result
        if result is not None and self._attempts == 0:
            result["words"] += 1      # n: дан ответ на новое слово

        # Единый компаратор (Этап 2, ТЗ §2.2): без учёта регистра,
        # «ё» и «е» — разные буквы
        if is_correct(user_word, self.current_word):
            play_sound(sounds[S.RIGHT])
            self._words_pending = False   # слово закрыто
            self.clear_win()
            self.next_word()
            return

        self._attempts += 1
        self._word_epoch += 1   # гасит повторы/анонсы этого слова до нового повтора
        if result is not None and self._attempts == 1:
            self._record_hard_word(self.current_word)

        play_sound(sounds[S.WRONG])
        self.clear_win()

        if self._attempts >= MAX_ATTEMPTS:
            # третья неудача: слово не решено; озвучиваем правильный
            # ответ и переходим к следующему слову (Этап 2, ТЗ §1)
            word  = self.current_word
            epoch = self._flow
            self.current_word = None
            self._words_pending = False   # попытки исчерпаны — слово закрыто
            if result is not None:
                result["unsolved"] += 1

            def _say_answer(epoch=epoch):
                if self._flow == epoch:
                    self.say_phrase(f"Правильно: {word}")

            def _advance(epoch=epoch):
                if self._flow == epoch:
                    self.next_word()

            self._schedule(config.DELAY_REVEAL_WORD, _say_answer)
            self._schedule(
                config.DELAY_REVEAL_WORD + config.DELAY_AFTER_SOUND, _advance,
            )
        else:
            # попытки остались: повтор того же слова — автоповтор после
            # неудачи (решение владельца), «.» — внеочередной повтор;
            # повтор не списывает попытку. Эпоха слова — новая на каждую
            # неудачу: прошлый повторы гасятся (быстрая вторая ошибка —
            # без двойного повтора), «стоп» гасит по flow
            word  = self.current_word
            epoch = self._word_epoch
            flow  = self._flow

            def _repeat(word=word, epoch=epoch, flow=flow):
                if self._word_epoch == epoch and self._flow == flow:
                    if word in words_for_dict:
                        play_sound(words_for_dict[word])
                    else:
                        self.say_phrase(word)

            self._schedule(config.DELAY_REVEAL_WORD, _repeat)

    def _stop(self):
        """«стоп» — досрочный выход (Этап 2, ТЗ §1): результат текущего
        диктанта сохраняется с completed=false, если оставались открытые
        слова; при n = 0 не сохраняется; оценка озвучивается сразу после
        «диктант завершён», если ещё не прозвучала (естественное
        завершение диктанта уже озвучило её)."""
        result    = self._current_result
        save_grade = None
        if result is not None and result["words"] > 0:
            result["completed"] = not self._words_pending
            save_grade = self._result_grade(result)
        self._save_current_dictation()
        self._finish()
        if save_grade is not None and not self._result_grade_announced:
            grade = save_grade
            epoch = self._flow

            def _say_grade(grade=grade, epoch=epoch):
                if self._flow == epoch:
                    self.say_phrase(f"Ваша оценка {grade}")

            self._schedule(config.DELAY_GRADE_ANNOUNCE, _say_grade)

    def _record_hard_word(self, word: str):
        """Слово вызвало трудность: не решено с первой попытки (Этап 2,
        ТЗ §1). Записывается ОДИН раз — и если решено позже, и если нет;
        в рамках одного результата дублей нет."""
        if self._current_result is None:
            return
        self._current_result["errors"] += 1
        if word not in self._current_result["mistakes"]:
            self._current_result["mistakes"].append(word)
