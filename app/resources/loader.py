"""
resources/loader.py

Реестр ресурсов: PNG-буквы и .ogg-звуки.

В отличие от прежней версии ничего не декодирует и не грузит в память
на этапе импорта (раньше здесь создавались 200+ pygame.mixer.Sound) —
модуль лишь сканирует каталоги и раздаёт лёгкие ссылки. Картинки и
звуки открываются потребителями по требованию.
"""

import os
import sys

from audio.backend import SoundRef
from dictionaries import letter_code_map, dictations
from core.logger import setup_logger

logger = setup_logger(__name__)


def resource_path(relative_path: str) -> str:
    """
    Корректный путь к ресурсам и в режиме скрипта, и в exe (PyInstaller).

    В режиме разработки: путь относительно КОРНЯ проекта
    В режиме .exe: путь относительно временной папки PyInstaller
    """
    if getattr(sys, "frozen", False):
        # Режим .exe - PyInstaller распаковывает в _MEIPASS
        base_dir = sys._MEIPASS
        logger.debug(f"Режим .exe, base_dir: {base_dir}")
    else:
        # Режим разработки - идем на уровень выше от resources/
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        logger.debug(f"Режим разработки, base_dir: {base_dir}")

    full_path = os.path.join(base_dir, relative_path)
    logger.debug(f"resource_path('{relative_path}') -> '{full_path}'")
    return full_path


# ── Буква Брайля: пути к картинке и звуку ─────────────────────────
class LetterResource:
    """Ленивый ресурс буквы: пути без загрузки содержимого."""

    __slots__ = ("image_path", "sound")

    def __init__(self, image_path: str | None, sound_path: str | None):
        self.image_path = image_path
        self.sound = SoundRef(sound_path)

    def play_sound(self):
        from audio import play_sound
        play_sound(self.sound)


# ── Сканирование images/ (только имена файлов) ────────────────────
images_dir = "images"
sounds_dir = "sounds"

letters_data: dict = {}

images_full_path = resource_path(images_dir)
logger.info(f"Сканирование букв в: {images_full_path}")

if not os.path.exists(images_full_path):
    logger.error(f"Папка images не найдена: {images_full_path}")
    raise FileNotFoundError(f"Папка images не найдена: {images_full_path}")

for image_file in os.listdir(images_full_path):
    if not image_file.endswith(".png"):
        continue

    letter_name = image_file.split("_")[-1].split(".")[0]
    image_path  = os.path.join(images_dir, image_file)
    sound_path  = os.path.join(sounds_dir, f"{letter_name}.ogg")

    if os.path.exists(resource_path(sound_path)):
        letter_code = letter_code_map.get(letter_name, -1)
        letters_data[letter_code] = (image_path, sound_path)
        logger.debug(f"Буква '{letter_name}' зарегистрирована (код: {letter_code})")
    else:
        logger.warning(f"Звук буквы «{letter_name}» не найден: {sound_path}")

# Специальный случай — перенабор (без картинки)
letters_data[-1] = (None, os.path.join(sounds_dir, "набрать букву заново.ogg"))

logger.info(f"Зарегистрировано букв: {len(letters_data)}")

# Звук буквы — абсолютный путь (как у картинок и слов ниже): в exe
# рабочий каталог не совпадает с каталогом ресурсов, относительный
# «sounds/а.ogg» там не находился и буквы звучали только из исходников
letters = {
    pin: LetterResource(img, resource_path(snd))
    for pin, (img, snd) in letters_data.items()
}

# PNG-пути по pin-коду (виджет загружает QPixmap по требованию)
images = {
    pin: resource_path(letter.image_path)
    for pin, letter in letters.items()
    if letter.image_path
}

# Пробел
if 0 not in images:
    space_path = resource_path(os.path.join("images", "пробел.png"))
    if os.path.exists(space_path):
        images[0] = space_path


# ── Звуки слов диктантов ──────────────────────────────────────────
words_sounds_dir = os.path.join(sounds_dir, "words")

# Плоский список всех слов из диктантов
all_words: list = []
for letter_words in dictations.values():
    all_words.extend(letter_words)

words_for_dict: dict = {}

for word in all_words:
    sound_path = os.path.join(words_sounds_dir, f"{word}.ogg")
    if os.path.exists(resource_path(sound_path)):
        words_for_dict[word] = SoundRef(resource_path(sound_path))
    else:
        # Пропущенные записи логируются, ссылка None безопасно
        # игнорируется при воспроизведении
        logger.warning(f"Звук слова «{word}» не найден — слово будет озвучено TTS")
        words_for_dict[word] = SoundRef(None)

# Регистронезависимый индекс: в словарях есть «Тома»/«Дима», ученик
# набирает строчными — раньше совпадения не было и шёл TTS
words_for_dict_lower = {w.lower(): ref for w, ref in words_for_dict.items()}
