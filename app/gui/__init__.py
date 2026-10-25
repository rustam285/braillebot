"""
gui/ — графический интерфейс на PySide6 (Qt) с Material-оформлением.

Страницы живут в одном процессе (QStackedWidget в главном окне),
поэтому переходы работают и в exe-сборке (закрывает Д-13: прежний
маршрутизатор запускал экраны через subprocess.Popen).
"""

from .main_window import MainWindow

__all__ = ["MainWindow"]
