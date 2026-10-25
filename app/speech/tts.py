"""
speech/tts.py

Асинхронный синтез речи через отдельный процесс.
pyttsx3 + sapi5 на Windows не переиспользует движок между вызовами
runAndWait() — поэтому каждая фраза = отдельный процесс.
"""

import multiprocessing


def _tts_process(text: str):
    import pyttsx3
    engine = pyttsx3.init()
    engine.setProperty("rate", 150)
    engine.setProperty("voice", "russian")
    engine.say(text)
    engine.runAndWait()
    engine.stop()


class TTSWorker:
    def __init__(self):
        self._proc: multiprocessing.Process | None = None

    def say(self, text: str):
        if self._proc and self._proc.is_alive():
            self._proc.terminate()
            self._proc.join(timeout=0.5)
        self._proc = multiprocessing.Process(
            target=_tts_process, args=(text,), daemon=True
        )
        self._proc.start()