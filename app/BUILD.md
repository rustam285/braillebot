# Компиляция Braille Bot в .exe файл

Инструкция по сборке исполняемого файла (.exe) для Windows с помощью PyInstaller.

---

## 📋 Требования

- Python 3.10+
- Все зависимости из `requirements.txt`
- PyInstaller

---

## 🚀 Быстрая сборка

### 1. Установка PyInstaller

```bash
pip install pyinstaller
```

### 2. Сборка основного приложения

```bash
pyinstaller --name="BrailleBot" --onefile --windowed --icon=icon.ico --add-data "images;images" --add-data "sounds;sounds" --add-data ".env" --hidden-import=pyttsx3.drivers --hidden-import=pyttsx3.drivers.sapi5 --hidden-import=psycopg2 --hidden-import=serial --collect-all pygame main.py
```

### 3. Результат

Исполняемый файл будет в папке `dist/BrailleBot.exe`

---

## 📦 Подробная инструкция

### Шаг 1: Подготовка проекта

1. **Убедитесь, что проект работает:**
```bash
python main.py
```

2. **Создайте иконку (опционально):**
   - Создайте файл `icon.ico` (256x256 пикселей)
   - Поместите в корень проекта

3. **Проверьте .env:**
   - `.env` НЕ должен включаться в .exe
   - Пользователи создадут свой .env после установки

---

### Шаг 2: Создание spec-файла

Создайте файл `BrailleBot.spec` для более гибкой настройки:

```python
# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('images', 'images'),
        ('sounds', 'sounds'),
        ('.env.example', '.'),
        ('README.md', '.'),
        ('INSTALL.md', '.'),
    ],
    hiddenimports=[
        'pyttsx3.drivers',
        'pyttsx3.drivers.sapi5',
        'psycopg2',
        'serial',
        'pygame',
        'dotenv',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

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
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # Без консоли (GUI приложение)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='icon.ico'  # Укажите путь к иконке
)
```

**Сборка из spec-файла:**
```bash
pyinstaller BrailleBot.spec
```

---

### Шаг 3: Сборка с консолью (для отладки)

Если нужно видеть логи и ошибки:

```bash
pyinstaller --name="BrailleBot_Debug" ^
    --onefile ^
    --console ^
    --add-data "images;images" ^
    --add-data "sounds;sounds" ^
    --hidden-import=pyttsx3.drivers.sapi5 ^
    --collect-all pygame ^
    main.py
```

---

## 🔧 Решение проблем

### Проблема 1: "Failed to execute script"

**Причина:** Отсутствуют скрытые импорты

**Решение:**
```bash
pyinstaller --hidden-import=pyttsx3.drivers.sapi5 ^
    --hidden-import=psycopg2 ^
    --hidden-import=serial.tools.list_ports ^
    main.py
```

---

### Проблема 2: Pygame не находит ресурсы

**Причина:** Неправильные пути к файлам

**Решение:** Используйте функцию для определения пути:

```python
# resources/loader.py
import sys
import os

def resource_path(relative_path):
    """Получить абсолютный путь к ресурсу (работает для .exe)"""
    try:
        # PyInstaller создает временную папку _MEIPASS
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    
    return os.path.join(base_path, relative_path)

# Использование:
image_path = resource_path("images/буква_а.png")
```

---

### Проблема 3: pyttsx3 не работает

**Причина:** Драйвер SAPI5 не включен

**Решение:**
```bash
pyinstaller --hidden-import=pyttsx3.drivers ^
    --hidden-import=pyttsx3.drivers.sapi5 ^
    main.py
```

---

### Проблема 4: Большой размер .exe

**Причина:** Включены все библиотеки

**Решение 1 - Исключить ненужное:**
```bash
pyinstaller --exclude-module=matplotlib ^
    --exclude-module=numpy ^
    --exclude-module=pandas ^
    main.py
```

**Решение 2 - UPX компрессия:**
```bash
# Скачайте UPX: https://upx.github.io/
pyinstaller --upx-dir=C:\upx main.py
```

**Решение 3 - Папка вместо одного файла:**
```bash
pyinstaller --onedir main.py
```

---

## 📁 Структура после сборки

### Вариант 1: --onefile (один файл)
```
dist/
└── BrailleBot.exe  (все включено)
```

### Вариант 2: --onedir (папка)
```
dist/
└── BrailleBot/
    ├── BrailleBot.exe
    ├── images/
    ├── sounds/
    └── _internal/  (библиотеки)
```

---

## 🎯 Рекомендуемая конфигурация

### Для разработки (с консолью):
```bash
pyinstaller BrailleBot_Debug.spec
```

### Для пользователей (без консоли):
```bash
pyinstaller BrailleBot.spec
```

---

## 📦 Создание установщика

### Вариант 1: Inno Setup (рекомендуется)

1. Скачайте Inno Setup: https://jrsoftware.org/isinfo.php

2. Создайте `installer.iss`:

```ini
[Setup]
AppName=Braille Bot
AppVersion=1.0
DefaultDirName={pf}\BrailleBot
DefaultGroupName=Braille Bot
OutputDir=installer
OutputBaseFilename=BrailleBot_Setup
Compression=lzma2
SolidCompression=yes

[Files]
Source: "dist\BrailleBot.exe"; DestDir: "{app}"
Source: ".env.example"; DestDir: "{app}"
Source: "README.md"; DestDir: "{app}"
Source: "INSTALL.md"; DestDir: "{app}"

[Icons]
Name: "{group}\Braille Bot"; Filename: "{app}\BrailleBot.exe"
Name: "{commondesktop}\Braille Bot"; Filename: "{app}\BrailleBot.exe"

[Run]
Filename: "{app}\BrailleBot.exe"; Description: "Запустить Braille Bot"; Flags: postinstall nowait skipifsilent
```

3. Компиляция:
```bash
iscc installer.iss
```

### Вариант 2: NSIS

1. Скачайте NSIS: https://nsis.sourceforge.io/

2. Создайте `installer.nsi` и скомпилируйте

---

## ⚠️ Важные замечания

### 1. База данных
- `.env` файл НЕ включается в .exe
- Пользователи должны создать свой `.env` после установки
- Включите `.env.example` в дистрибутив

### 2. Arduino
- Драйверы Arduino НЕ включены
- Пользователи должны установить драйверы отдельно
- Добавьте инструкцию в README

### 3. Антивирусы
- PyInstaller .exe могут быть помечены как вирусы
- Подпишите .exe цифровой подписью (опционально)
- Добавьте исключение в Windows Defender

### 4. Размер файла
- Ожидаемый размер: 50-150 МБ
- Зависит от включенных библиотек
- Используйте UPX для сжатия

---

## 🔐 Цифровая подпись (опционально)

Для избежания предупреждений Windows:

1. Получите сертификат подписи кода
2. Подпишите .exe:

```bash
signtool sign /f certificate.pfx /p password /t http://timestamp.digicert.com dist\BrailleBot.exe
```

---

## 📋 Чеклист перед релизом

- [ ] Проект работает локально
- [ ] Все зависимости в requirements.txt
- [ ] Создан .env.example
- [ ] Обновлен README.md
- [ ] Создана иконка icon.ico
- [ ] Собран .exe без ошибок
- [ ] Протестирован .exe на чистой системе
- [ ] Создан установщик (опционально)
- [ ] Подписан цифровой подписью (опционально)

---

## 🐛 Отладка

### Запуск с логами:
```bash
# Соберите с консолью
pyinstaller --console main.py

# Запустите и смотрите ошибки
dist\main.exe
```

### Проверка включенных файлов:
```bash
# Посмотрите что включено в .exe
pyi-archive_viewer dist\BrailleBot.exe
```

---

## 📞 Поддержка

Если возникли проблемы:
1. Проверьте логи в `logs/braille_bot.log`
2. Запустите debug версию с консолью
3. Проверьте все пути к ресурсам
4. Убедитесь что все hidden-imports указаны

---

## 🎉 Готово!

После успешной сборки у вас будет:
- `dist/BrailleBot.exe` - готовое приложение
- `installer/BrailleBot_Setup.exe` - установщик (опционально)

Распространяйте вместе с:
- `.env.example`
- `README.md`
- `INSTALL.md`
