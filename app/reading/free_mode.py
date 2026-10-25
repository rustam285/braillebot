"""
reading/free_mode.py

Логика свободного набора текста:
накопление слова, отрисовка, озвучивание.

Используется из BrailleAppAdaptive (пока он не разбит полностью)
и в будущем из core/app.py напрямую.
"""

import pygame
from recognition.braille_table import pin_to_char, is_valid
from dictionaries               import play_sound
from speech.tts                 import TTSWorker
from config                     import config


class FreeMode:
    """
    Управляет накоплением и отображением набранного слова.
    Не знает про конкретный режим ввода — получает уже готовый pin.
    """

    def __init__(self, screen: pygame.Surface, letters: dict,
                 images: dict, words_for_dict: dict, all_words: list):
        self.screen = screen
        self.letters = letters
        self.images = images
        self.words_for_dict = words_for_dict
        self.all_words = all_words
        self.tts = TTSWorker()

        self.s_word: list = []
        self._letter_start_x = 0
        self._letter_start_y = 0
        self.update_layout(screen.get_width(), screen.get_height())

    def update_layout(self, w: int, h: int):
        self._letter_start_x = int(w * 0.35)
        self._letter_start_y = int(h * 0.01)


    def add_letter(self, pin: int) -> bool:
        """
        Добавляет букву в слово по pin-коду.
        Возвращает True если буква добавлена успешно.
        """
        if pin not in self.letters:
            return False

        self.letters[pin].play_sound()
        char = pin_to_char(pin)
        img  = self.images.get(pin)
        if img:
            self.s_word.append((img, char))
            self.draw_word()
        return True


    def delete_last(self):
        """Удаляет последнюю добавленную букву."""
        if self.s_word:
            self.s_word.pop()
            self.draw_word() if self.s_word else self._clear()

    def clear_word(self):
        """Полностью очищает слово."""
        self.s_word.clear()
        self._clear()


    def speak_word(self):
        """Озвучивает всё накопленное слово."""
        if not self.s_word:
            self.tts.say("Слово пустое")
            return
        phrase = "".join(char for _, char in self.s_word)
        if phrase.lower() in self.all_words:
            play_sound(self.words_for_dict[phrase.lower()])
        else:
            self.tts.say(phrase)

    def preview_letter(self, pin: int):
        """Озвучивает букву по текущим точкам не добавляя в слово."""
        if pin == 0:
            self.tts.say("Точки не выбраны")
            return
        if pin in self.letters:
            self.letters[pin].play_sound()
        else:
            self.tts.say("Неизвестная комбинация")

    def draw_word(self):
        """Перерисовывает накопленное слово на экране."""
        self._clear()
        x, y = self._letter_start_x, self._letter_start_y
        w    = self.screen.get_width()
        for img, _ in self.s_word:
            self.screen.blit(img, (x, y))
            iw, ih = img.get_size()
            x += iw + 5
            if x > w - iw:
                x, y = self._letter_start_x, y + ih + 5

    def _clear(self):
        self.screen.fill(config.COLOR_GRAY)

    # ── Доступ к тексту ──────────────────────────────────────────
    def get_text(self) -> str:
        """Возвращает набранный текст строкой."""
        return "".join(char for _, char in self.s_word)

    def is_empty(self) -> bool:
        return len(self.s_word) == 0