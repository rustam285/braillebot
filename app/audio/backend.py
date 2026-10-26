"""
audio/backend.py

Потоковое воспроизведение .ogg без GUI-зависимостей.

Отличия от прежнего pygame.mixer:
- звуки не декодируются при старте — только по требованию, с LRU-кэшем
  (в памяти максимум CACHE_SIZE декодированных клипов);
- play() ставит звук в очередь одному потоку-проигрывателю: порядок
  воспроизведения гарантирован, ничего не обрывается на полуслове;
- stop_all() очищает очередь и останавливает текущий клип.
"""

from __future__ import annotations

import os
import queue
import threading
from collections import OrderedDict
from typing import Callable

from core.logger import setup_logger

logger = setup_logger(__name__)

# Сколько декодированных клипов держать в памяти (слова диктантов
# повторяются — кэш заметно ускоряет повторы, остальное экономит RAM)
CACHE_SIZE = 40

_cache: "OrderedDict[str, tuple]" = OrderedDict()   # path -> (data, samplerate)
_cache_lock = threading.Lock()
_queue: "queue.Queue[tuple | None]" = queue.Queue()
_worker_started = False
_worker_lock = threading.Lock()


class SoundRef:
    """
    Лёгкая ссылка на звуковой файл.

    Заменяет загрузку pygame.mixer.Sound в момент импорта: объект весит
    несколько байт, сам файл декодируется только при воспроизведении.
    """

    __slots__ = ("path",)

    def __init__(self, path: str | None):
        self.path = path

    def __repr__(self) -> str:
        return f"SoundRef({os.path.basename(self.path)!r})" if self.path \
               else "SoundRef(None)"


def _load(path: str):
    """Декодирует файл (с кэшем). Возвращает (data, samplerate)."""
    with _cache_lock:
        cached = _cache.get(path)
        if cached is not None:
            _cache.move_to_end(path)
            return cached

    import soundfile as sf
    data, sr = sf.read(path, dtype="float32", always_2d=True)

    with _cache_lock:
        _cache[path] = (data, sr)
        _cache.move_to_end(path)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return data, sr


_worker_failed = False   # True, если звуковой стек недоступен


def _worker():
    """Поток-проигрыватель: берёт пути из очереди и играет их по порядку."""
    global _worker_failed
    try:
        import sounddevice as sd
    except Exception:
        _worker_failed = True
        logger.exception("sounddevice недоступен — воспроизведение отключено")
        return

    while True:
        item = _queue.get()
        if item is None:                     # сигнал выхода
            break
        path = item
        try:
            data, sr = _load(path)
            sd.play(data, sr)                # неблокирующий старт
            sd.wait()                        # ждём окончания клипа
        except Exception as e:
            # Нет аудиоустройства / битый файл — не роняем приложение:
            # для незрячего ученика обрыв звука хуже, чем падение окна
            logger.error(f"Ошибка воспроизведения {path}: {e}")


def _ensure_worker():
    global _worker_started
    with _worker_lock:
        if not _worker_started:
            threading.Thread(
                target=_worker, name="audio-player", daemon=True
            ).start()
            _worker_started = True


def play(ref: SoundRef | str):
    """Ставит звук в очередь воспроизведения (неблокирующе)."""
    path = ref.path if isinstance(ref, SoundRef) else ref
    if not path:
        return
    if not os.path.exists(path):
        logger.warning(f"Звуковой файл не найден: {path}")
        return
    _ensure_worker()
    if _worker_failed:
        return
    _queue.put(path)


def play_sound(ref: SoundRef | None):
    """Совместимость со старым API: play_sound(sounds[7]) / play_sound(None)."""
    if ref is not None:
        play(ref)


def stop_all():
    """Прерывает текущий звук и очищает очередь."""
    while not _queue.empty():
        try:
            _queue.get_nowait()
        except queue.Empty:
            break
    try:
        import sounddevice as sd
        sd.stop()
    except Exception:
        pass
