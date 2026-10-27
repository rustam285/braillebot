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
    # "russian" — не валидный voice-id для sapi5 (молча игнорируется);
    # выбираем русский голос строго по ru-ru/имени, иначе системный
    for v in engine.getProperty("voices"):
        voice_text = (v.id + " " + v.name).lower()
        if "ru-ru" in voice_text or "russian" in voice_text:
            engine.setProperty("voice", v.id)
            break
    engine.say(text)
    engine.runAndWait()
    engine.stop()


class TTSWorker:
    def __init__(self):
        self._proc: multiprocessing.Process | None = None

    def say(self, text: str):
        if self._proc and self._proc.is_alive():
            # Прерываем предыдущую фразу: под Windows terminate() — это
            # TerminateProcess, после него join() возвращается почти
            # мгновенно, так что 0.2 с — верхняя граница, а не регулярная
            # пауза GUI-потока. join нужен, чтобы не копились дескрипторы
            # завершённых процессов и дочерний SAPI-процесс не держал
            # аудиоустройство.
            self._proc.terminate()
            self._proc.join(timeout=0.2)
        self._proc = multiprocessing.Process(
            target=_tts_process, args=(text,), daemon=True
        )
        self._proc.start()

    def stop_after_current(self, timeout: float = 3.0):
        """Мягкая остановка при выходе из приложения: даём текущей фразе
        дозвучать — daemon-процесс иначе убивается интерпретатором на
        полуслове. Зависший SAPI не должен подвешивать закрытие окна,
        поэтому после таймаута процесс завершается принудительно."""
        if self._proc and self._proc.is_alive():
            self._proc.join(timeout)
            if self._proc.is_alive():
                self._proc.terminate()
                self._proc.join(timeout=0.2)


_tts_singleton: TTSWorker | None = None


def get_tts() -> TTSWorker:
    """Единый воркер на приложение: тренажёр и диктант раньше создавали
    по своему TTSWorker и говорили поверх друг друга."""
    global _tts_singleton
    if _tts_singleton is None:
        _tts_singleton = TTSWorker()
    return _tts_singleton