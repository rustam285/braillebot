"""
ui/main_menu.py
"""

import pygame
import sys
from core.router import router
from config import config


class MainMenu:
    BTN_W, BTN_H = config.MENU_BUTTON_WIDTH, config.MENU_BUTTON_HEIGHT
    START_Y      = config.MENU_START_Y
    SPACING      = config.MENU_SPACING

    def __init__(self, screen: pygame.Surface):
        self.screen = screen
        self.font   = pygame.font.SysFont(config.FONT_NAME, config.FONT_SIZE_MEDIUM)
        self.font_s = pygame.font.SysFont(config.FONT_NAME, config.FONT_SIZE_TINY)
        self.clock  = pygame.time.Clock()

        self.buttons = [
            {
                "label":  "1. Матрица герконов",
                "action": lambda: router.go("arduino"),
                "color":  config.COLOR_MENU_BLUE,
                "hover":  config.COLOR_MENU_BLUE_DARK,
            },
            {
                "label":  "2. Цифровая клавиатура",
                "action": lambda: router.go("free"),
                "color":  config.COLOR_MENU_BLUE,
                "hover":  config.COLOR_MENU_BLUE_DARK,
            },
            {
                "label":  "3. Модуль диктантов",
                "action": lambda: router.go("dictation"),
                "color":  config.COLOR_MENU_BLUE,
                "hover":  config.COLOR_MENU_BLUE_DARK,
            },
            {
                "label":  "4. Прогресс учеников (VK)",
                "action": lambda: router.go("vk"),
                "color":  config.COLOR_MENU_GREEN,
                "hover":  config.COLOR_MENU_GREEN_DARK,
            },
        ]

        W, H = screen.get_size()
        self.rects = [
            pygame.Rect(
                (W - self.BTN_W) // 2,
                self.START_Y + i * self.SPACING,
                self.BTN_W, self.BTN_H,
            )
            for i in range(len(self.buttons))
        ]

        self.hint = self.font_s.render(
            "Tab — смена раскладки  |  Пробел — режим диктанта",
            True, (200, 200, 200),
        )

    def draw(self):
        W, H = self.screen.get_size()
        self.screen.fill(config.COLOR_WHITE)

        for i, rect in enumerate(self.rects):
            hovered = rect.collidepoint(pygame.mouse.get_pos())
            color   = self.buttons[i]["hover"] if hovered else self.buttons[i]["color"]
            pygame.draw.rect(self.screen, color, rect, border_radius=config.MENU_BORDER_RADIUS)
            surf = self.font.render(self.buttons[i]["label"], True, config.COLOR_WHITE)
            self.screen.blit(surf, surf.get_rect(center=rect.center))

        self.screen.blit(
            self.hint,
            self.hint.get_rect(center=(W // 2, H - 20)),
        )

    def handle(self, ev: pygame.event.Event):
        if ev.type == pygame.VIDEORESIZE:
            W, H = ev.w, ev.h
            self.screen = pygame.display.set_mode((W, H), pygame.RESIZABLE)
            # Пересчитываем позиции кнопок
            self.rects = [
                pygame.Rect(
                    (W - self.BTN_W) // 2,
                    self.START_Y + i * self.SPACING,
                    self.BTN_W, self.BTN_H,
                )
                for i in range(len(self.buttons))
            ]

        elif ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
            for i, rect in enumerate(self.rects):
                if rect.collidepoint(ev.pos):
                    self.buttons[i]["action"]()

    def run(self):
        while True:
            for ev in pygame.event.get():
                if ev.type == pygame.QUIT:
                    pygame.quit()
                    sys.exit()
                self.handle(ev)

            self.draw()
            pygame.display.flip()
            self.clock.tick(config.FPS)