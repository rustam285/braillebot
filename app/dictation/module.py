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
        self.db.save_result(
            student_id     = self.student_id,
            dictation_name = self.current_letter,
            errors         = self._current_result["errors"],
            mistakes       = self._current_result["mistakes"],
            grade          = self._current_result["grade"],
        )
        self.student_data[self.student_id][self.today][self.current_letter] = (
            self._current_result.copy()
        )
        self._current_result = None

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
            self._current_result = {"errors": 0, "mistakes": [], "grade": 10}

            if self.current_letter == "Начальный диктант":
                play_sound(sounds[S.ANNOUNCE_INIT])
                self._schedule(
                    config.DELAY_INITIAL_DICTATION,
                    lambda: self._begin_words(words),
                )
            else:
                play_sound(sounds[S.ANNOUNCE_LETTER])
                letter_pin = letter_code_map[self.current_letter.lower()]

                def _announce_letter():
                    letters[letter_pin].play_sound()
                    self._begin_words(words)

                self._schedule(
                    config.DELAY_LETTER_ANNOUNCEMENT, _announce_letter
                )

        except StopIteration:
            self._finish()

    def _finish(self):
        self.clear_win()
        play_sound(sounds[S.DONE])
        self.current_letter    = None
        self.current_word      = None
        self._current_result   = None
        self.word_queue        = None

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
            self._word_epoch += 1
            epoch = self._word_epoch

            def _say_word_command(word=word, epoch=epoch):
                play_sound(sounds[S.TYPE_WORD])
                def _play(word=word, epoch=epoch):
                    if self._word_epoch == epoch and word in words_for_dict:
                        play_sound(words_for_dict[word])
                self._schedule(config.DELAY_BEFORE_WORD, _play)

            self._schedule(config.DELAY_AFTER_SOUND, _say_word_command)

        except StopIteration:
            self.next_letter()


    def check_word(self, user_word: str):
        if user_word.lower() == "стоп":
            self._save_current_dictation()
            self._finish()
            return

        if not self.current_word:
            return                    # слово ещё не объявлено — тишина
        if not user_word:
            # Случайный Numpad − — не ошибка, но и не тишина
            # (для незрячего тихий отказ равен зависанию)
            play_sound(sounds[S.TYPE_WORD])   # «наберите слово»
            return

        # Сравнение без учёта регистра: тренажёр передаёт слово
        # в нижнем регистре, а в словаре есть слова с заглавной буквой
        # («Тома», «Дима») — раньше они всегда засчитывались как ошибка
        if user_word.lower() == self.current_word.lower():
            play_sound(sounds[S.RIGHT])
        else:
            play_sound(sounds[S.WRONG])
            self._record_mistake(self.current_word)

        self.clear_win()
        self.next_word()

    def _record_mistake(self, word: str):
        if self._current_result is None:
            return
        self._current_result["errors"] += 1
        self._current_result["mistakes"].append(word)
        self._current_result["grade"] = max(
            1, self._current_result["grade"] - 1
        )
