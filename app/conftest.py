"""
conftest.py

Добавляет корень приложения в sys.path, чтобы pytest находил пакеты
(recognition, dictation, dictionaries) независимо от того, из какой
папки запущены тесты.

Запуск:  python -m pytest tests   (из папки app)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
