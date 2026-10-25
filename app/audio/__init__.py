"""
audio/ — воспроизведение звуков без привязки к GUI-фреймворку.

Замена pygame.mixer: soundfile читает .ogg (libsndfile), sounddevice
выводит через PortAudio. Загрузка ленивая (по требованию) с LRU-кэшем,
поэтому при старте в память не декодируются все 200+ файлов.
"""

from .backend import SoundRef, play, play_sound, stop_all
from .sounds import sounds, S

__all__ = ["SoundRef", "play", "play_sound", "stop_all", "sounds", "S"]
