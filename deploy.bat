@echo off
rem ============================================================================
rem  deploy.bat — развертывание системы Braille Bot в школе-интернате
rem ============================================================================
rem  Что делает скрипт:
rem    1. Проверяет наличие Python 3.10+ и pip;
rem    2. Создает общее виртуальное окружение .venv и ставит зависимости
rem       приложения (app) и VK-бота (vk_bot);
rem    3. Создает файлы конфигурации .env из шаблонов .env.example;
rem    4. Настраивает базу данных:
rem         - если рядом есть папка pgsql (портативный PostgreSQL) —
rem           запускает сервер на порту 5433 и проверяет схему автоматически;
rem         - иначе предлагает инициализацию установленного PostgreSQL
rem           схемой db\schema.sql или работу с облаком Supabase;
rem    5. Проверяет соединение с базой данных;
rem    6. Запускает выбранный сервис или всю систему сразу
rem       (приложение / VK-бот / админ-панель / автотесты).
rem
rem  Скрипт лежит в корне релиза рядом с папками app, vk_bot и db.
rem ============================================================================

chcp 65001 >nul
rem UTF-8 режим Python для всех запусков ниже: без него вывод эмодзи и
rem юникода в консоли cp866/cp1251 падает с UnicodeEncodeError
set "PYTHONUTF8=1"
setlocal EnableExtensions
title Развертывание Braille Bot
cd /d "%~dp0"

echo ============================================================================
echo   Braille Bot — развертывание. Шаги сопровождаются проверками.
echo   При любой ошибке скрипт остановится и подскажет, что сделать.
echo ============================================================================

rem ────────────────────────────────────────────────────────────────────────────
rem ШАГ 1. Поиск Python (сначала py-launcher, затем python в PATH)
rem ────────────────────────────────────────────────────────────────────────────
set "PY_CMD="
py -3 -c "print(1)" >nul 2>&1
if not errorlevel 1 set "PY_CMD=py -3"

if not defined PY_CMD (
    python -c "print(1)" >nul 2>&1
    if not errorlevel 1 set "PY_CMD=python"
)

if not defined PY_CMD (
    echo.
    echo   [ОШИБКА] Python не найден.
    echo   Установите Python 3.10 или новее с python.org
    echo   и при установке отметьте галочку "Add Python to PATH",
    echo   затем запустите этот скрипт заново.
    goto :fail
)

echo   [1/7] Python найден: %PY_CMD%

rem Проверка версии: нужна 3.10 или выше
%PY_CMD% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
    echo.
    echo   [ОШИБКА] Требуется Python 3.10 или новее. Установите актуальную
    echo   версию с python.org и перезапустите скрипт.
    goto :fail
)

rem ────────────────────────────────────────────────────────────────────────────
rem ШАГ 2. Виртуальное окружение (общее для приложения и бота)
rem ────────────────────────────────────────────────────────────────────────────
echo   [2/7] Подготовка виртуального окружения .venv ...
if not exist ".venv\Scripts\python.exe" (
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo   [ОШИБКА] Не удалось создать виртуальное окружение.
        goto :fail
    )
)
set "VPY=.venv\Scripts\python.exe"
if not exist "%VPY%" (
    echo   [ОШИБКА] Виртуальное окружение не создано: отсутствует %VPY%
    goto :fail
)

rem ────────────────────────────────────────────────────────────────────────────
rem ШАГ 3. Установка зависимостей (версии зафиксированы в requirements.txt)
rem ────────────────────────────────────────────────────────────────────────────
echo   [3/7] Установка зависимостей. При первом запуске занимает 2-5 минут ...
"%VPY%" -m pip install --quiet --disable-pip-version-check -r app\requirements.txt
if errorlevel 1 (
    echo.
    echo   [ОШИБКА] Не удалось установить зависимости приложения.
    echo   Проверьте доступ к интернету и повторите запуск.
    goto :fail
)
"%VPY%" -m pip install --quiet --disable-pip-version-check -r vk_bot\requirements.txt
if errorlevel 1 (
    echo.
    echo   [ОШИБКА] Не удалось установить зависимости VK-бота.
    goto :fail
)

rem ────────────────────────────────────────────────────────────────────────────
rem ШАГ 4. Конфигурационные файлы .env (секреты НИКОГДА не вшиваются в код)
rem ────────────────────────────────────────────────────────────────────────────
echo   [4/7] Подготовка конфигурации ...
if not exist "app\.env" (
    copy /y "app\.env.example" "app\.env" >nul
    echo     - создан app\.env        — заполните DATABASE_URL
)
if not exist "vk_bot\.env" (
    copy /y "vk_bot\.env.example" "vk_bot\.env" >nul
    echo     - создан vk_bot\.env     — заполните VK_TOKEN, GROUP_ID,
    echo       DATABASE_URL и ALLOWED_USER_IDS — без белого списка ID
    echo       преподавателей бот не запустится, защита персональных данных
)

rem ────────────────────────────────────────────────────────────────────────────
rem ШАГ 5. База данных.
rem        Вариант А: рядом лежит портативный PostgreSQL (папка pgsql) —
rem                   запускаем его и проверяем схему автоматически.
rem        Вариант Б: меню — установленный PostgreSQL / Supabase / пропустить.
rem ────────────────────────────────────────────────────────────────────────────
echo   [5/7] Настройка базы данных.
if exist "pgsql\bin\pg_ctl.exe" goto :portable_db

echo     1 - локальный PostgreSQL в школе, сервер уже установлен
echo     2 - используется облако Supabase, пропустить
echo     3 - пропустить, настрою позже
choice /c 123 /n /m "Выберите вариант 1-2-3: "
if errorlevel 3 goto :after_db
if errorlevel 2 (
    echo     - пропускаю инициализацию, считая что БД уже существует
    goto :after_db
)

rem ── Вариант Б-1: установленный PostgreSQL ──
set "PSQL="
psql --version >nul 2>&1
if not errorlevel 1 set "PSQL=psql"
if not defined PSQL if exist "C:\Program Files\PostgreSQL\16\bin\psql.exe" set "PSQL=C:\Program Files\PostgreSQL\16\bin\psql.exe"
if not defined PSQL if exist "C:\Program Files\PostgreSQL\15\bin\psql.exe" set "PSQL=C:\Program Files\PostgreSQL\15\bin\psql.exe"

if not defined PSQL (
    echo.
    echo   [ОШИБКА] Утилита psql не найдена. Установите PostgreSQL 16+
    echo   с postgresql.org и повторите запуск, либо создайте базу вручную
    echo   по инструкции в project.md, раздел 4.5.
    goto :fail
)

echo     Создание базы braille. Потребуется пароль пользователя postgres.
"%PSQL%" -U postgres -c "CREATE DATABASE braille;" 2>nul
rem база могла уже существовать — это не ошибка
echo     Применение схемы db\schema.sql ...
"%PSQL%" -U postgres -d braille -f db\schema.sql
if errorlevel 1 (
    echo   [ОШИБКА] Не удалось применить схему. Проверьте пароль и что
    echo   служба PostgreSQL запущена ^(services.msc^).
    goto :fail
)
echo     Конвертация старых дат db\migrate_dates.sql — если база пустая,
echo     скрипт просто ничего не изменит ...
"%PSQL%" -U postgres -d braille -f db\migrate_dates.sql >nul
echo.
echo     База создана. Теперь в app\.env и vk_bot\.env укажите:
echo       DATABASE_URL=postgresql://postgres:ВАШ_ПАРОЛЬ@localhost:5432/braille
echo     Открою блокноты — после правки сохраните файлы и закройте.
pause
start notepad app\.env
start notepad vk_bot\.env
goto :after_db

rem ── Вариант А: портативный PostgreSQL в папке pgsql (порт 5433) ──
:portable_db
echo     Обнаружен портативный PostgreSQL в папке pgsql — работаю с ним.
pgsql\bin\pg_isready.exe -h localhost -p 5433 >nul 2>&1
if not errorlevel 1 goto :portable_ready
echo     Сервер не запущен — запускаю ...
pgsql\bin\pg_ctl.exe -D pgsql\data -o "-p 5433" -l pgsql\server.log -w start
if errorlevel 1 (
    echo   [ОШИБКА] Локальный сервер базы данных не запустился.
    echo   Журнал: pgsql\server.log. Если папку переносили с другого ПК,
    echo   инициализируйте базу заново по инструкции в MIGRATION.md.
    goto :fail
)
:portable_ready
echo     Сервер базы данных работает, порт 5433.

rem — база braille существует?
pgsql\bin\psql.exe -h localhost -p 5433 -U postgres -d braille -t -A -c "SELECT 1;" >nul 2>&1
if not errorlevel 1 goto :portable_tables
pgsql\bin\createdb.exe -h localhost -p 5433 -U postgres braille
if errorlevel 1 (
    echo   [ОШИБКА] Не удалось создать базу braille.
    goto :fail
)
echo     База braille создана.

rem — схема применена? (ожидаем ровно 3 таблицы в public)
:portable_tables
set "TABLES=0"
pgsql\bin\psql.exe -h localhost -p 5433 -U postgres -d braille -t -A -c "SELECT count(*) FROM information_schema.tables WHERE table_schema='public';" >"%TEMP%\braille_tables.txt" 2>nul
set /p TABLES= <"%TEMP%\braille_tables.txt"
del "%TEMP%\braille_tables.txt" >nul 2>&1
if "%TABLES%"=="3" goto :portable_done
echo     Схема не найдена — применяю db\schema.sql ...
pgsql\bin\psql.exe -h localhost -p 5433 -U postgres -d braille -q -f db\schema.sql
if errorlevel 1 (
    echo   [ОШИБКА] Не удалось применить схему БД.
    goto :fail
)
echo     Конвертация старых дат db\migrate_dates.sql ...
pgsql\bin\psql.exe -h localhost -p 5433 -U postgres -d braille -q -f db\migrate_dates.sql >nul 2>&1

:portable_done
echo     Локальная база готова: postgresql://postgres@localhost:5433/braille
echo     Убедитесь, что DATABASE_URL в app\.env и vk_bot\.env указывает на нее.
goto :after_db

:after_db

rem ────────────────────────────────────────────────────────────────────────────
rem ШАГ 6. Проверка соединения с базой по DATABASE_URL из app\.env
rem ────────────────────────────────────────────────────────────────────────────
echo   [6/7] Проверка соединения с базой данных ...
"%VPY%" -c "from dotenv import load_dotenv; import os, psycopg2; load_dotenv(r'app\.env'); u=os.getenv('DATABASE_URL',''); psycopg2.connect(u, connect_timeout=5).close() if u else (_ for _ in ()).throw(SystemExit('DATABASE_URL не заполнен в app\\.env'))" >nul 2>&1
if errorlevel 1 (
    echo.
    echo   [ОШИБКА] Соединение с базой НЕ установлено.
    echo   Проверьте DATABASE_URL в app\.env: для портативной базы это
    echo   postgresql://postgres@localhost:5433/braille
    echo   Также проверьте, запущен ли сервер и доступность сети.
    echo   Продолжить без базы нельзя: приложение и бот хранят результаты в БД.
    goto :fail
)
echo     Соединение установлено.

rem ────────────────────────────────────────────────────────────────────────────
rem ШАГ 7. Проверка ресурсов приложения и меню запуска
rem ────────────────────────────────────────────────────────────────────────────
echo   [7/7] Проверка ресурсов приложения ...
pushd app
"..\%VPY%" test_paths.py >nul 2>&1
if errorlevel 1 goto :res_fail
popd
echo     Ресурсы на месте.
goto :menu

:res_fail
popd
echo.
echo   [ОШИБКА] Проверка ресурсов приложения не прошла. Подробности:
pushd app
"..\%VPY%" test_paths.py
popd
echo.
echo   Папки images и sounds должны лежать рядом с main.py в папке app.
echo   Если файлы на месте, а ошибка повторяется — сообщите разработчику.
goto :fail

:menu
echo.
echo ============================================================================
echo   Что запустить?
echo     1 - приложение-тренажер, рабочее место ученика
echo     2 - VK-бот для преподавателя, нужен интернет
echo     3 - админ-панель: список учеников, удаление записей
echo     4 - запустить ВСЮ СИСТЕМУ: тренажер + VK-бот + админ-панель
echo     5 - автотесты, 197 проверок
echo     6 - выход
echo ============================================================================
choice /c 123456 /n /m "Выберите 1-6: "
if errorlevel 6 goto :ok
if errorlevel 5 (
    "%VPY%" -m pytest app\tests -q
    echo.
    pause
    goto :menu
)
if errorlevel 4 (
    echo   Запуск всей системы: тренажер, VK-бот и админ-панель.
    echo   Откроются три окна. Для остановки закройте их.
    start "Braille Bot — ученик" cmd /k "cd /d app && ..\.venv\Scripts\python.exe main.py"
    start "VK-бот Braille" cmd /k "cd /d vk_bot && ..\.venv\Scripts\python.exe vk_dictation_bot.py"
    start "Админ-панель Braille" cmd /k "cd /d app && ..\.venv\Scripts\python.exe main.py --mode admin"
    goto :menu
)
if errorlevel 3 (
    echo   Запуск админ-панели. Для остановки закройте окно.
    echo   Управление: стрелки и мышь, F5 — обновить, Delete — удалить ученика.
    start "Админ-панель Braille" cmd /k "cd /d app && ..\.venv\Scripts\python.exe main.py --mode admin"
    goto :menu
)
if errorlevel 2 (
    echo   Запуск VK-бота. Для остановки закройте окно или Ctrl+C.
    start "VK-бот Braille" cmd /k "cd /d vk_bot && ..\.venv\Scripts\python.exe vk_dictation_bot.py"
    goto :menu
)
echo   Запуск приложения. Выход: кнопка "В меню" и крестик окна.
start "Braille Bot — ученик" cmd /k "cd /d app && ..\.venv\Scripts\python.exe main.py"
goto :menu

:ok
echo.
echo   Готово. Окна сервисов открываются отдельно.
echo   Напоминание: перед передачей кому-либо удалите файлы .env,
echo   а старые токен VK и пароль Supabase отзовите — см. AUDIT.md, раздел 5.
endlocal
exit /b 0

:fail
echo.
echo   Развертывание ПРЕРВАНО. Исправьте указанную проблему и запустите заново.
pause
endlocal
exit /b 1
