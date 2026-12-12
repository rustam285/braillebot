"""
gui/main_window.py

Главное окно: QStackedWidget со страницами и внутрипроцессная
навигация. Замена core/router.py: переходы между экранами работают
внутри одного процесса (и одной сборки exe) — закрывает дефект Д-13,
когда в frozen-exe кнопки меню перезапускали приложение.
"""

from __future__ import annotations

from PySide6.QtWidgets import QMainWindow, QStackedWidget

from audio import stop_all
from config import config
from core.logger import setup_logger
from .pages import MenuPage, TrainerPage, ArduinoPage, MathPage, SubjectsPage
from .admin_panel import AdminPanel

logger = setup_logger(__name__)


class MainWindow(QMainWindow):
    def __init__(self, mode: str = "menu", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Брайль Бот — тренажёр шрифта Брайля")
        self._admin_window: AdminPanel | None = None

        # Окно — доли рабочего стола (как в pygame-версии тренажёра)
        screen = self.screen() or self.window().screen()
        if screen is not None:
            g = screen.availableGeometry()
            self.resize(
                int(g.width() * config.WINDOW_WIDTH_RATIO),
                int(g.height() * config.WINDOW_HEIGHT_RATIO),
            )
        self.setMinimumSize(800, 600)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.menu_page    = MenuPage(self.navigate)
        # Режим применяем один раз — в конструкторе страницы; повторный
        # navigate(...) проигрывал приветствие диктанта дважды
        self.trainer_page = TrainerPage(
            self.navigate,
            mode=mode if mode in ("free", "dictation") else "free",
        )
        self.arduino_page = ArduinoPage(self.navigate)
        self.math_page    = MathPage(self.navigate)
        self.subjects_page = SubjectsPage(self.navigate)

        for page in (self.menu_page, self.trainer_page, self.math_page,
                     self.subjects_page, self.arduino_page):
            self.stack.addWidget(page)

        # Стартовая страница (main.py --mode free/dictation/menu)
        if mode in ("free", "dictation"):
            self.stack.setCurrentWidget(self.trainer_page)
            self.trainer_page.setFocus()
        else:
            self.stack.setCurrentWidget(self.menu_page)

    # ── Навигация ─────────────────────────────────────────────────
    def navigate(self, name: str, **kwargs):
        """Внутрипроцессный переход между экранами."""
        if name == "menu":
            self.stack.setCurrentWidget(self.menu_page)
            self.menu_page.setFocus()
        elif name == "trainer":
            mode = kwargs.get("mode", "free")
            self.stack.setCurrentWidget(self.trainer_page)
            self.trainer_page._apply_mode(mode)
            self.trainer_page.setFocus()
        elif name == "math":
            self.stack.setCurrentWidget(self.math_page)
            self.math_page.setFocus()
        elif name == "subjects":
            self.stack.setCurrentWidget(self.subjects_page)
            self.subjects_page.setFocus()
        elif name == "arduino":
            self.stack.setCurrentWidget(self.arduino_page)
            self.arduino_page.setFocus()
        elif name == "admin":
            self.open_admin()
        else:
            logger.warning(f"Неизвестный экран: {name!r}")

    def open_admin(self):
        """Админ-панель — отдельное окно преподавателя."""
        if self._admin_window is None:
            self._admin_window = AdminPanel()
        self._admin_window.show()
        self._admin_window.raise_()
        self._admin_window.activateWindow()

    # ── Выход ─────────────────────────────────────────────────────
    def closeEvent(self, event):
        """Аккуратный выход (T-21): без этого закрытие окна убивало
        daemon-потоки и процессы на полуслове — незрячий ученик терял
        финальную фразу. Порядок: сначала отменяем будущие шаги диктанта
        и глушим очередь звуков, даём текущей фразе TTS дозвучать, затем
        закрываем serial-порт. Пулы БД закрываются отдельно, по
        aboutToQuit в gui/app.py."""
        if self.trainer_page.dictation_module is not None:
            self.trainer_page.dictation_module.shutdown()
        stop_all()
        self.trainer_page.tts.stop_after_current()
        arduino = self.arduino_page
        arduino.poll_timer.stop()
        if arduino.reader:
            arduino.reader.close()
            arduino.reader = None
        # Экран «Математика» держит свою копию serial-порта (poll-цикл
        # матрицы) — закрываем и её; «Предметы» — своя (этап 4)
        math_pg = self.math_page
        math_pg.poll_timer.stop()
        if math_pg.reader:
            math_pg.reader.close()
            math_pg.reader = None
        subjects_pg = self.subjects_page
        subjects_pg.poll_timer.stop()
        if subjects_pg.reader:
            subjects_pg.reader.close()
            subjects_pg.reader = None
        super().closeEvent(event)
