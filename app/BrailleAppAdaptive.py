"""
BrailleAppAdaptive.py

Основное приложение: свободный набор и диктанты.
Вся логика делегирована пакетам:
    input_modes/  — ввод и раскладки
    reading/      — накопление слова
    dictation/    — диктант
    speech/       — TTS
    database/     — БД
"""

import pygame
from pygame.locals import *
import sys
import multiprocessing
import argparse

from input_modes        import InputHandler, ModeManager
from reading            import FreeMode
from dictation          import DictationModule
from speech             import TTSWorker
from database           import StudentDB
from resources          import letters, images, words_for_dict, all_words
from core.session       import session
from dictionaries       import play_sound, sounds
from config             import config


class BrailleApp:
    def __init__(self):
        pygame.init()
        pygame.mixer.init()

        info   = pygame.display.Info()
        self.W = int(info.current_w * config.WINDOW_WIDTH_RATIO)
        self.H = int(info.current_h * config.WINDOW_HEIGHT_RATIO)
        self.sc    = pygame.display.set_mode((self.W, self.H), pygame.RESIZABLE)
        self.clock = pygame.time.Clock()
        self.font  = pygame.font.SysFont(config.FONT_NAME, config.FONT_SIZE_LARGE)
        self.font_small = pygame.font.SysFont(config.FONT_NAME, config.FONT_SIZE_SMALL)

        self.tts      = TTSWorker()
        self.db       = StudentDB()
        self.input    = InputHandler()
        self.modes    = ModeManager(self.tts)
        self.free     = FreeMode(self.sc, letters, images, words_for_dict, all_words)

        self.dictation_module        = None
        self.waiting_for_student_id  = False
        self.typed_id: str           = ""

        self._update_positions()


    def _update_positions(self):
        self.circle_radius    = int(self.W * config.BRAILLE_CIRCLE_RADIUS_RATIO)
        self.circle_positions = [
            (int(self.W * x), int(self.H * y))
            for x, y in config.BRAILLE_DOT_POSITIONS
        ]

    def _clear_screen(self):
        self.sc.fill(config.COLOR_GRAY)

    def _clear_braille_dots(self):
        for pos in self.circle_positions:
            pygame.draw.circle(self.sc, config.COLOR_GRAY, pos, self.circle_radius)

    def _highlight_dot(self, idx: int):
        pygame.draw.circle(self.sc, config.COLOR_BLUE,
                           self.circle_positions[idx], self.circle_radius)


    def _enter_dictation_mode(self):
        session.mode                = "dictation"
        self.waiting_for_student_id = True
        self._clear_screen()
        play_sound(sounds[7])
        pygame.time.delay(4000)
        play_sound(sounds[9])

    def _enter_free_mode(self):
        session.mode         = "free"
        self.dictation_module = None
        session.student_id   = None
        self.input.reset()
        self.free.clear_word()
        self._clear_screen()

    def _switch_mode(self):
        if session.mode == "free":
            self._enter_dictation_mode()
        else:
            self._enter_free_mode()

    def _load_student(self):
        self.db.ensure_student(session.student_id)
        self.dictation_module = DictationModule(
            session.student_id, self, self.db
        )
        self.dictation_module.next_letter()
        self._clear_screen()

    # ── Подсказка ────────────────────────────────────────────────
    def _draw_hint(self):
        if self.modes.name == "horizontal":
            lines = [
                "Enter — добавить букву  |  Backspace — удалить  |  Esc — сбросить точки",
                "G — прослушать букву  |  H — прослушать слово  |  Tab — сменить раскладку",
            ]
        else:
            lines = [
                "KP+ — добавить букву  |  Backspace — удалить  |  Esc — сбросить точки",
                "KP_Enter — прослушать букву  |  KP. — прослушать слово  |  Tab — раскладка",
            ]
        y = self.H - len(lines) * 22 - 5
        for line in lines:
            s = self.font_small.render(line, True, config.COLOR_BLACK)
            self.sc.blit(s, (self.W // 2 - s.get_width() // 2, y))
            y += 22

    def _draw_student_id_prompt(self):
        self.sc.fill(config.COLOR_GRAY)
        p = self.font.render("Введите код ученика:", True, config.COLOR_BLACK)
        e = self.font.render(self.typed_id + "|", True, config.COLOR_BLACK)
        self.sc.blit(p, (self.W // 2 - p.get_width() // 2, self.H // 2 - 50))
        self.sc.blit(e, (self.W // 2 - e.get_width() // 2, self.H // 2))


    def _on_keydown(self, event):
        # Ввод кода ученика
        if self.waiting_for_student_id:
            if event.key == K_BACKSPACE:
                self.typed_id = self.typed_id[:-1]
            elif event.key == K_RETURN or event.key == K_KP_RETURN:
                session.student_id          = self.typed_id
                self.typed_id               = ""
                self.waiting_for_student_id = False
                self._load_student()
            elif event.unicode.isprintable() and len(event.unicode) == 1:
                self.typed_id += event.unicode
            return

        # Tab — смена раскладки
        if event.key == K_TAB:
            mode = self.modes.cycle()
            session.input_mode = mode.name()
            self.input.reset()
            self._clear_screen()
            return

        # Space — смена режима диктант/свободный
        if event.key == K_SPACE:
            self._switch_mode()
            return

        # Брайлевские точки
        idx = self.input.press(event.key, self.modes.key_map)
        if idx is not None:
            self._highlight_dot(idx)
            return

        # Управляющие клавиши
        is_hz = (self.modes.name == "horizontal")

        if is_hz:
            if event.key == K_RETURN:
                self.free.add_letter(self.input.pin); self.input.reset()
            elif event.key == K_BACKSPACE:
                self.free.delete_last()
            elif event.key == K_ESCAPE:
                self.input.reset(); self._clear_braille_dots()
                if not self.free.is_empty(): self.free.draw_word()
            elif event.key == K_g:
                self.free.preview_letter(self.input.pin)
            elif event.key == K_h:
                self.free.speak_word()
            elif event.key == K_KP_MINUS:
                self._submit_word()
        else:
            if event.key == K_KP_ENTER:
                self.free.preview_letter(self.input.pin)
            elif event.key == K_KP_PLUS:
                self.free.add_letter(self.input.pin); self.input.reset()
            elif event.key == K_KP_PERIOD:
                self.free.speak_word()
            elif event.key == K_KP_MINUS:
                self._submit_word()
            elif event.key == K_KP0:
                self._clear_screen(); self.free.clear_word(); self.input.reset()
            elif event.key == K_BACKSPACE:
                self.free.delete_last()
            elif event.key == K_ESCAPE:
                self.input.reset(); self._clear_braille_dots()
                if not self.free.is_empty(): self.free.draw_word()

    def _submit_word(self):
        if session.mode == "free":
            self.free.speak_word()
        elif session.mode == "dictation" and self.dictation_module:
            self.dictation_module.check_word(self.free.get_text().strip().lower())
            self.free.clear_word()


    def run(self):
        self._clear_screen()
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    pygame.quit(); sys.exit()
                elif event.type == VIDEORESIZE:
                    self.W, self.H = event.w, event.h
                    self.sc = pygame.display.set_mode(
                        (self.W, self.H), pygame.RESIZABLE
                    )
                    self._update_positions()
                    self.free.update_layout(self.W, self.H)
                elif event.type == pygame.KEYDOWN:
                    self._on_keydown(event)

            if self.waiting_for_student_id:
                self._draw_student_id_prompt()
            else:
                self._draw_hint()

            pygame.display.flip()
            self.clock.tick(config.FPS)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["free", "dictation"], default="free")
    args = parser.parse_args()

    app = BrailleApp()
    if args.mode == "dictation":
        app._enter_dictation_mode()
    app.run()