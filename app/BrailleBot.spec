# -*- mode: python ; coding: utf-8 -*-
"""
BrailleBot.spec

Конфигурация PyInstaller для сборки Braille Bot в .exe файл.

Использование:
    pyinstaller BrailleBot.spec

Результат:
    dist/BrailleBot.exe
"""

block_cipher = None

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        # Ресурсы приложения
        ('images', 'images'),
        ('sounds', 'sounds'),

        # Документация.
        # ВАЖНО: .env сюда добавлять нельзя — пароль БД окажется
        # внутри распространяемого exe (конфиг кладётся рядом с exe)
        ('README.md', '.'),
        ('INSTALL.md', '.'),
    ],
    hiddenimports=[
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

        # Pygame
        'pygame',
        'pygame.mixer',
        'pygame.font',

        # Другое
        'dotenv',
        'multiprocessing',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # Исключаем ненужные модули для уменьшения размера
        'matplotlib',
        'numpy',
        'pandas',
        'scipy',
        'IPython',
        'notebook',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Собираем все в один архив
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

# Создаем исполняемый файл
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='BrailleBot',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,  # Сжатие UPX (если установлен)
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # GUI приложение без консоли
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='icon.ico'  # Укажите путь к иконке (если есть)
)
