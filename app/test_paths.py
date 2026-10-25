"""
test_paths.py

Тестовый скрипт для проверки путей к ресурсам.
Запустите перед main.py чтобы убедиться что все пути корректны.

Маркеры [OK]/[FAIL] вместо эмодзи: скрипт должен работать в любой
консоли Windows (cp866/cp1251) и при перенаправлении вывода.
"""

import os
import sys

# Добавляем текущую директорию в путь
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Незакодируемые в текущей кодировке символы заменяются, а не роняют скрипт
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except Exception:
        pass

print("=" * 60)
print("ПРОВЕРКА ПУТЕЙ К РЕСУРСАМ")
print("=" * 60)

# Текущая директория
cwd = os.getcwd()
print(f"\n1. Текущая директория: {cwd}")

# Проверка папок
folders = ["images", "sounds", "sounds/words"]
print(f"\n2. Проверка папок:")
for folder in folders:
    exists = os.path.exists(folder)
    status = "[OK]" if exists else "[FAIL]"
    print(f"   {status} {folder}: {exists}")
    if exists:
        count = len([f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f))])
        print(f"      Файлов: {count}")

# Проверка критичных файлов
critical_files = [
    "sounds/набрать букву заново.ogg",
    "sounds/а.ogg",
    "sounds/б.ogg",
    "images/буква_а.png",
    "images/буква_б.png",
]

print(f"\n3. Проверка критичных файлов:")
for file in critical_files:
    exists = os.path.exists(file)
    status = "[OK]" if exists else "[FAIL]"
    print(f"   {status} {file}")

# Проверка resource_path из loader.py
print(f"\n4. Проверка функции resource_path():")
try:
    # Импортируем только функцию, не весь модуль
    sys.path.insert(0, os.path.join(cwd, "resources"))

    # Создаем временную функцию resource_path
    def resource_path(relative_path: str) -> str:
        if getattr(sys, "frozen", False):
            base_dir = sys._MEIPASS
        else:
            # В режиме разработки - корень проекта
            base_dir = cwd
        return os.path.join(base_dir, relative_path)

    test_paths = [
        "sounds/а.ogg",
        "images/буква_а.png",
        "sounds/набрать букву заново.ogg",
    ]

    for path in test_paths:
        full_path = resource_path(path)
        exists = os.path.exists(full_path)
        status = "[OK]" if exists else "[FAIL]"
        print(f"   {status} {path}")
        print(f"      -> {full_path}")

except Exception as e:
    print(f"   [FAIL] Ошибка: {e}")

# Проверка .env
print(f"\n5. Проверка конфигурации:")
env_exists = os.path.exists(".env")
env_example_exists = os.path.exists(".env.example")
print(f"   {'[OK]' if env_exists else '[FAIL]'} .env: {env_exists}")
print(f"   {'[OK]' if env_example_exists else '[!]'} .env.example: {env_example_exists}")

if not env_exists:
    print(f"   [!] ВНИМАНИЕ: Создайте .env файл из .env.example")

print("\n" + "=" * 60)
print("ПРОВЕРКА ЗАВЕРШЕНА")
print("=" * 60)

# Итоговый статус
all_folders_exist = all(os.path.exists(f) for f in folders)
all_critical_exist = all(os.path.exists(f) for f in critical_files)

if all_folders_exist and all_critical_exist:
    print("\n[OK] Все проверки пройдены! Можно запускать main.py")
    sys.exit(0)
else:
    print("\n[FAIL] Обнаружены проблемы. Проверьте пути выше.")
    sys.exit(1)
