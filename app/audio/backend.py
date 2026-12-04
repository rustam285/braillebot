"""
audio/backend.py

Воспроизведение .ogg без GUI-зависимостей.

Устройство (после исправления Д-20):
- один постоянно открытый выходной поток (sounddevice.OutputStream):
  его колбэк читает «текущий» клип из кэша декодирования, поэтому
  старт нового звука не требует открывать поток и ждать очередь;
- play() немедленно ЗАМЕНЯЕТ звучащий клип: последнее действие ученика
  важнее предыдущего. Прежняя версия складывала клипы в очередь
  единственному потоку-воркеру, и отклик на нажатие клавиши ждал
  окончания предыдущего клипа: превью буквы по Numpad Enter и
  добавление той же буквы по Numpad + — один клик дважды, второй
  звучал только через ~0.5–1 с (регрессия против pygame.mixer,
  где 8 каналов играли независимо и сразу);
- файлы декодируются лениво, с LRU-кэшем (CACHE_SIZE клипов); моно
  приводится к стерео — среди .ogg есть и те, и другие, а поток
  открывается в едином формате 44100 Гц / 2 канала;
- stop_all() обнуляет текущий клип: тишина наступает в пределах
  одного буфера потока (~20 мс), не блокируя вызывающий поток.
"""

from __future__ import annotations

import os
import threading
from collections import OrderedDict

from core.logger import setup_logger

logger = setup_logger(__name__)

# Сколько декодированных клипов держать в памяти (слова диктантов
# повторяются — кэш заметно ускоряет повторы, остальное экономит RAM)
CACHE_SIZE = 40

# Единый формат выходного потока: все 204 клипа sounds/ — 44100 Гц
# (проверено при исправлении Д-20), моно приводится к стерео
SAMPLE_RATE = 44100
CHANNELS = 2

_cache: "OrderedDict[str, tuple]" = OrderedDict()   # path -> (data, samplerate)
_cache_lock = threading.Lock()


class SoundRef:
    """
    Лёгкая ссылка на звуковой файл.

    Заменяет загрузку pygame.mixer.Sound в момент импорта: объект весит
    несколько байт, сам файл декодируется только при воспроизведении.
    """

    __slots__ = ("path",)

    def __init__(self, path: str | None):
        self.path = path

    def __repr__(self):
        return f"SoundRef({os.path.basename(self.path)!r})" if self.path \
               else "SoundRef(None)"


def _to_stereo(data):
    """Моно-клип → стерео (дублирование канала)."""
    if data.shape[1] == 1:
        import numpy as np
        data = np.repeat(data, 2, axis=1)
    return data


def _load(path: str):
    """Декодирует файл (с кэшем). Возвращает (data, samplerate),
    data — float32, всегда 2 канала (формат выходного потока)."""
    with _cache_lock:
        cached = _cache.get(path)
        if cached is not None:
            _cache.move_to_end(path)
            return cached

    import soundfile as sf
    data, sr = sf.read(path, dtype="float32", always_2d=True)
    data = _to_stereo(data)

    with _cache_lock:
        _cache[path] = (data, sr)
        _cache.move_to_end(path)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return data, sr


# ── Постоянный поток воспроизведения ─────────────────────────────────
# Текущий клип: None — тишина, иначе (data, позиция_кадра). play()
# заменяет пару целиком под локом; колбэк тоже работает под этим же
# локом — состояние всегда согласовано, гонок «доиграть старое /
# запустить новое» нет.

_current: tuple | None = None
_current_lock = threading.Lock()

_stream = None            # sounddevice.OutputStream, создаётся при первом play()
_stream_lock = threading.Lock()
_stream_failed = False    # True, если звуковой стек недоступен


def _callback(out_data, frames: int, _time, _status):
    """Колбэк PortAudio: заполняет буфер текущим клипом, остаток —
    нулями. Клип закончился — тишина, поток не закрывается (он «горячий»:
    следующий play() звучит сразу, без открытия устройства)."""
    global _current
    with _current_lock:
        if _current is None:
            out_data.fill(0)
            return
        data, pos = _current
        take = min(len(data) - pos, frames)
        out_data[:take] = data[pos:pos + take]
        if take < frames:
            out_data[take:] = 0.0
        pos += take
        _current = (data, pos) if pos < len(data) else None


def _ensure_stream():
    """Открывает выходной поток при первом воспроизведении.

    Лениво: offscreen-проверки и машины без звуковой карты не трогают
    PortAudio вовсе (это же — точка подмены в тестах).
    """
    global _stream, _stream_failed
    if _stream is not None or _stream_failed:
        return
    with _stream_lock:
        if _stream is not None or _stream_failed:
            return
        try:
            import sounddevice as sd
            stream = sd.OutputStream(
                samplerate=SAMPLE_RATE, channels=CHANNELS,
                dtype="float32", blocksize=1024, latency="low",
                callback=_callback,
            )
            stream.start()
            _stream = stream
        except Exception:
            _stream_failed = True
            logger.exception(
                "Звуковой поток недоступен — воспроизведение отключено"
            )


def play(ref: SoundRef | str):
    """Воспроизводит звук немедленно, прерывая текущий (неблокирующе)."""
    global _current
    path = ref.path if isinstance(ref, SoundRef) else ref
    if not path:
        return
    if not os.path.exists(path):
        logger.warning(f"Звуковой файл не найден: {path}")
        return
    if _stream_failed:
        return
    _ensure_stream()
    if _stream_failed:
        return
    try:
        data, _sr = _load(path)
    except Exception as e:
        # Битый файл — не роняем приложение: для незрячего ученика обрыв
        # звука хуже, чем падение окна
        logger.error(f"Ошибка декодирования {path}: {e}")
        return
    with _current_lock:
        _current = (data, 0)


def play_sound(ref: SoundRef | None):
    """Совместимость со старым API: play_sound(sounds[7]) / play_sound(None)."""
    if ref is not None:
        play(ref)


def stop_all():
    """Тишина немедленно: клип сбрасывается, буфер доигрывает нулями
    в пределах одного блока (~20 мс). Поток остаётся открытым."""
    global _current
    with _current_lock:
        _current = None
