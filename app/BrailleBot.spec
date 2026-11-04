# -*- mode: python ; coding: utf-8 -*-
"""
BrailleBot.spec

Конфигурация PyInstaller для сборки Braille Bot (GUI на PySide6).

Использование:
    pyinstaller BrailleBot.spec

Результат:
    dist/BrailleBot/BrailleBot.exe   (режим onedir — все библиотеки
    лежат рядом с exe и не распаковываются в temp при каждом старте,
    что заметно быстрее на школьных HDD)

Важно:
- .env сюда добавлять нельзя — пароль БД окажется внутри
  распространяемой папки (конфиг кладётся рядом с exe);
- переходы между экранами внутрипроцессные (QStackedWidget), поэтому
  все кнопки меню работают и в exe (раньше subprocess-маршрутизация
  в exe запускала копию главного меню — дефект Д-13).
"""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# qt-material хранит темы (.xml) и шаблоны как данные пакета —
# PyInstaller их не находит автоматически
qt_material_datas = collect_data_files('qt_material')

# numpy 2.x импортирует подмодули лениво (через __getattr__ в
# numpy/__init__.py) — статический анализ PyInstaller их не видит.
# Без них первый же import numpy в exe падал («No module named
# numpy._core._exceptions») и умирал ВЕСЬ звук: soundfile импортирует
# numpy при декодировании первого .ogg
numpy_hiddenimports = collect_submodules('numpy')

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        # Ресурсы приложения
        ('images', 'images'),
        ('sounds', 'sounds'),
    ] + qt_material_datas,
    hiddenimports=[
        # Аудио: numpy целиком (см. numpy_hiddenimports выше)
        *numpy_hiddenimports,

        # TTS
        'pyttsx3',
        'pyttsx3.drivers',
        'pyttsx3.drivers.sapi5',

        # База данных
        'psycopg2',
        'psycopg2.extras',
        'psycopg2.pool',

        # Arduino
        'serial',
        'serial.tools',
        'serial.tools.list_ports',

        # GUI / Material-тема
        'qt_material',

        # Аудио (PortAudio/libsndfile подтягиваются хуками hooks-contrib)
        'sounddevice',
        'soundfile',

        # Другое
        'dotenv',
        'multiprocessing',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Тяжёлые и не используемые пакеты.
        # ВНИМАНИЕ: numpy исключать нельзя — soundfile возвращает массивы numpy
        'matplotlib',
        'pandas',
        'scipy',
        'IPython',
        'notebook',
        'tkinter',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='BrailleBot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    console=False,  # GUI приложение без консоли
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='icon.ico',
)

# onedir: библиотеки и данные рядом с exe (быстрый старт, без распаковки в temp)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='BrailleBot',
)

# Установщик драйвера CH340 рядом с exe (НЕ в _internal — datas PyInstaller
# кладёт именно туда, а школьный техник должен видеть bat глазами):
# без этого драйвера Windows не создаёт COM-порт для матрицы герконов
# (клоны Arduino на чипе CH340, код устройства 28). Драйвер ставится на
# ПК один раз, поэтому рядом с приложением, а не внутрь него.
import os
import shutil

from PyInstaller.config import CONF

_dist_dir = os.path.join(CONF['distpath'], 'BrailleBot')
os.makedirs(os.path.join(_dist_dir, 'driver'), exist_ok=True)
shutil.copy2('install_arduino_driver.bat',
             os.path.join(_dist_dir, 'install_arduino_driver.bat'))
shutil.copy2(os.path.join('driver', 'CH341SER.ZIP'),
             os.path.join(_dist_dir, 'driver', 'CH341SER.ZIP'))
