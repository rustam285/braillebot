
import multiprocessing
from core.app import App

if __name__ == "__main__":
    # Обязательно для multiprocessing на Windows:
    # без этого TTS-процессы рекурсивно создают новые окна
    multiprocessing.freeze_support()
    App().run()