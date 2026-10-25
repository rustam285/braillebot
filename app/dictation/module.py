"""
dictation/module.py
"""

import datetime
import threading
import pygame

from dictionaries import letters_for_dictations, sounds, play_sound
from resources.loader import words_for_dict, letters
from database import StudentDB
from speech.tts import TTSWorker
from .queue_builder import build_word_list, get_available_dictations


class DictationModule:
    def __init__(self, student_id: str, braille_app, db: StudentDB):
        self.student_id  = student_id
        self.braille_app = braille_app
        self.db          = db
        self.today       = datetime.date.today().strftime("%Y-%m-%d")  # ISO: корректная сортировка и единый формат с БД
        self.tts         = TTSWorker()

        self._load_progress()

        self.current_letter: str | None = None
        self.current_word:   str | None = None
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
    def _load_progress(self):
        self.student_data = {
            self.student_id: self.db.get_student_progress(self.student_id)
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
        self.braille_app._clear_screen()
        self.braille_app.free.clear_word()
        self.braille_app.input.reset()

    def next_letter(self):
        self._save_current_dictation()
        try:
            self.current_letter  = next(self.dictation_queue)
            words                = build_word_list(
                self.current_letter, self.words_history
            )
            self._current_result = {"errors": 0, "mistakes": [], "grade": 10}

            if self.current_letter == "Начальный диктант":
                play_sound(sounds[8])
                pygame.time.delay(5500)
            else:
                from dictionaries import letter_code_map
                play_sound(sounds[6])
                pygame.time.delay(4500)
                letters[letter_code_map[self.current_letter.lower()]].play_sound()

            self.word_queue = iter(words)
            self.next_word()

        except StopIteration:
            self.clear_win()
            play_sound(sounds[0])
            self.current_letter  = None
            self.current_word    = None
            self._current_result = None

    def next_word(self):
        if self.word_queue is None:
            self.next_letter()
            return
        try:
            self.current_word = next(self.word_queue)
            pygame.time.delay(2500)
            play_sound(sounds[2])
            pygame.time.delay(2500)
            play_sound(words_for_dict[self.current_word])
        except StopIteration:
            self.next_letter()


    def check_word(self, user_word: str):
        if user_word.lower() == "стоп":
            self._save_current_dictation()
            play_sound(sounds[0])
            self.clear_win()
            self.current_letter  = None
            self.current_word    = None
            self._current_result = None
            return

        if not self.current_word:
            return

        # Сравнение без учёта регистра: BrailleAppAdaptive передаёт слово
        # в нижнем регистре, а в словаре есть слова с заглавной буквой
        # («Тома», «Дима») — раньше они всегда засчитывались как ошибка
        if user_word.lower() == self.current_word.lower():
            play_sound(sounds[5])
        else:
            play_sound(sounds[4])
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