"""
core/router.py

Маршрутизатор — знает какие экраны существуют и как между ними переключаться.
Это единственное место где перечислены все «страницы» приложения.

Использование:
    from core.router import router
    router.go("admin")
    router.go("dictation", student_id="Ученик 3")
"""

from __future__ import annotations
import subprocess
import sys
import os
import webbrowser


class Router:
    """
    Маршрутизатор экранов.

    Экраны запускаются как отдельные процессы (через subprocess),
    чтобы каждый модуль мог иметь своё pygame-окно — это сохраняет
    текущую архитектуру MainMenu без переписывания всей логики.

    В будущем можно перейти на pygame Scenes без смены интерфейса Router.
    """

    def __init__(self):
        # Корень проекта — папка где лежит main.py
        self._base = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )

    def _run(self, *args: str):
        subprocess.Popen([sys.executable, *args])

    def go(self, screen: str, **kwargs):
        """
        Переход на экран.

        Поддерживаемые значения screen:
            "free"       — свободный набор (BrailleAppAdaptive)
            "dictation"  — режим диктанта  (BrailleAppAdaptive --mode dictation)
            "arduino"    — матрица герконов (arduino)
            "admin"      — панель администратора (compact)
            "admin_wide" — панель администратора (wide, бывший admin1.py)
            "vk"         — открывает группу VK в браузере
        """
        routes = {
            "free":       self._go_free,
            "dictation":  self._go_dictation,
            "arduino":    self._go_arduino,
            "admin":      self._go_admin,
            "admin_wide": self._go_admin_wide,
            "vk":         self._go_vk,
        }
        handler = routes.get(screen)
        if handler is None:
            raise ValueError(f"Неизвестный экран: {screen!r}")
        handler(**kwargs)

    # ── Конкретные маршруты ───────────────────────────────────────
    def _go_free(self, **_):
        self._run(os.path.join(self._base, "BrailleAppAdaptive.py"))

    def _go_dictation(self, **_):
        self._run(os.path.join(self._base, "BrailleAppAdaptive.py"), "--mode", "dictation")

    def _go_arduino(self, **_):
        self._run(os.path.join(self._base, "arduino.py"))

    def _go_admin(self, **_):
        self._run("-m", "admin.panel")

    def _go_admin_wide(self, **_):
        self._run("-m", "admin.panel", "--wide")

    def _go_vk(self, **_):
        webbrowser.open("https://vk.com/brailleadaptive")


# Синглтон
router = Router()