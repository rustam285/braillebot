"""
Точка входа приложения-тренажёра «Брайль Бот» (GUI на PySide6).

Запуск:
    python main.py                  — главное меню
    python main.py --mode free      — тренажёр, свободный набор
    python main.py --mode dictation — тренажёр, диктант (ввод кода ученика)
    python main.py --mode admin     — панель администратора преподавателя
"""

import argparse
import multiprocessing

if __name__ == "__main__":
    # Обязательно для multiprocessing на Windows:
    # без этого TTS-процессы рекурсивно создают новые окна
    multiprocessing.freeze_support()

    parser = argparse.ArgumentParser(description="Тренажёр шрифта Брайля")
    parser.add_argument(
        "--mode",
        choices=["menu", "free", "dictation", "admin"],
        default="menu",
        help="стартовый экран приложения",
    )
    args = parser.parse_args()

    from gui.app import run
    raise SystemExit(run(mode=args.mode))
