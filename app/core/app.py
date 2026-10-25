"""
core/app.py

Точка входа в pygame-приложение.
Инициализирует pygame, создаёт главное окно и запускает MainMenu.

Вызывается из main.py:
    from core.app import App
    App().run()
"""

import pygame
import sys


class App:
    """
    Обёртка над pygame: init → MainMenu → quit.
    Вся остальная логика делегируется ui.main_menu.MainMenu.
    """

    def __init__(self):
        pygame.init()
        pygame.mixer.init()

    def run(self):
        # Импорт здесь (не на уровне модуля) чтобы pygame.init()
        # уже был вызван к моменту создания шрифтов в MainMenu
        from ui.main_menu import MainMenu

        screen = pygame.display.set_mode((600, 450))
        pygame.display.set_caption("Брайль — главное меню")

        MainMenu(screen).run()

        pygame.quit()
        sys.exit()